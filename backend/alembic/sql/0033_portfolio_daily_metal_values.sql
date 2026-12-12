-- Daily holdings are captured alongside the existing aggregate, without backfilling it.
CREATE TABLE public.portfolio_daily_metal_values (
    daily_value_id bigint NOT NULL,
    coin_id bigint NOT NULL,
    quantity numeric(20,8) NOT NULL,
    cost_basis numeric(20,8) NOT NULL,
    current_value numeric(26,2),
    unrealized_pl numeric(26,2),
    unrealized_pl_percent numeric(38,2),
    allocation_percent numeric(5,2),
    observation_id bigint,
    valuation_review_revision bigint,
    unavailable_reason text,
    CONSTRAINT pk_portfolio_daily_metal_values PRIMARY KEY (daily_value_id, coin_id),
    CONSTRAINT fk_portfolio_daily_metal_values_parent FOREIGN KEY (daily_value_id)
        REFERENCES public.portfolio_daily_values (id) ON DELETE RESTRICT,
    CONSTRAINT fk_portfolio_daily_metal_values_coin FOREIGN KEY (coin_id)
        REFERENCES public.coins (id) ON DELETE RESTRICT,
    CONSTRAINT fk_portfolio_daily_metal_values_observation FOREIGN KEY (observation_id, coin_id)
        REFERENCES public.metal_observations (id, coin_id) ON DELETE RESTRICT,
    CONSTRAINT fk_portfolio_daily_metal_values_review FOREIGN KEY (valuation_review_revision)
        REFERENCES public.metal_source_reviews (revision) ON DELETE RESTRICT,
    CONSTRAINT ck_portfolio_daily_metal_values_holding CHECK (
        quantity>0 AND quantity<1e12 AND quantity=trunc(quantity,3)
        AND cost_basis>=0 AND cost_basis<1e12 AND cost_basis=trunc(cost_basis,2)),
    CONSTRAINT ck_portfolio_daily_metal_values_amounts CHECK (
        current_value>=0 AND current_value<1e24 AND unrealized_pl>-1e24 AND unrealized_pl<1e24
        AND (unrealized_pl_percent IS NULL
             OR (unrealized_pl_percent>=-100 AND unrealized_pl_percent<1e36))
        AND (allocation_percent IS NULL OR allocation_percent BETWEEN 0 AND 100)),
    CONSTRAINT ck_portfolio_daily_metal_values_evidence CHECK (
        (unavailable_reason IS NULL AND observation_id IS NOT NULL
         AND valuation_review_revision IS NOT NULL AND current_value IS NOT NULL
         AND unrealized_pl IS NOT NULL AND ((cost_basis=0)=(unrealized_pl_percent IS NULL)))
        OR (unavailable_reason IS NOT NULL
            AND unavailable_reason IN ('price_missing','price_expired','review_unavailable')
            AND observation_id IS NULL AND valuation_review_revision IS NULL
            AND current_value IS NULL AND unrealized_pl IS NULL
            AND unrealized_pl_percent IS NULL AND allocation_percent IS NULL))
);

CREATE INDEX ix_portfolio_daily_metal_values_observation
    ON public.portfolio_daily_metal_values (observation_id, coin_id);
CREATE INDEX ix_portfolio_daily_metal_values_review
    ON public.portfolio_daily_metal_values (valuation_review_revision);

CREATE TRIGGER portfolio_daily_metal_value_is_immutable
    BEFORE UPDATE OR DELETE ON public.portfolio_daily_metal_values
    FOR EACH ROW EXECUTE FUNCTION public.reject_metal_evidence_mutation();

REVOKE ALL ON public.portfolio_daily_metal_values
    FROM PUBLIC, birja_app, birja_scheduler, birja_action_operator;

CREATE FUNCTION public.append_portfolio_daily_value(
    p_user bigint, p_portfolio bigint, p_day date, p_captured_at timestamptz,
    p_starting_cash numeric, p_total_value numeric, p_valuation_complete boolean, p_metals jsonb
)
RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,pg_temp AS $capture$
DECLARE
    fields CONSTANT text[] := ARRAY[
        'coin_id','quantity','cost_basis','current_value','unrealized_pl',
        'unrealized_pl_percent','allocation_percent','observation_id',
        'valuation_review_revision','unavailable_reason'
    ];
    parent_id bigint;
    symbol_slot integer;
    entry jsonb;
    fact public.portfolio_daily_metal_values%ROWTYPE;
    price numeric;
    gross numeric;
    gain numeric;
    expected numeric[];
BEGIN
    IF NOT public.lock_portfolio_daily_value_root(p_user, p_portfolio) THEN
        RETURN false;
    END IF;
    IF p_day IS NULL OR NOT isfinite(p_day)
       OR p_captured_at IS NULL OR NOT isfinite(p_captured_at)
       OR (p_captured_at AT TIME ZONE 'UTC')::date <> p_day
       OR (p_captured_at AT TIME ZONE 'UTC')::time < TIME '22:00'
       OR p_valuation_complete IS DISTINCT FROM (p_total_value IS NOT NULL)
       OR (p_total_value IS NOT NULL AND p_total_value <> trunc(p_total_value,2))
       OR p_starting_cash IS DISTINCT FROM (
           SELECT starting_cash FROM public.accounts WHERE id=p_portfolio AND user_id=p_user
       )
    THEN
        RAISE EXCEPTION 'invalid daily portfolio snapshot' USING ERRCODE='23514';
    END IF;

    -- Match the collector and review publisher's roster lock order. The
    -- ordinary snapshot reader already holds these locks in its transaction.
    FOR symbol_slot IN
        SELECT roster.slot
        FROM (VALUES ('XAU',0),('XAG',1),('XPT',2)) AS roster(symbol,slot)
        WHERE EXISTS (
            SELECT 1 FROM public.holdings h JOIN public.coins c ON c.id=h.coin_id
            WHERE h.portfolio_id=p_portfolio AND h.user_id=p_user AND h.quantity>0
              AND c.asset_class='metal' AND c.symbol=roster.symbol
        )
        ORDER BY roster.slot
    LOOP
        PERFORM pg_advisory_xact_lock(1026033001, symbol_slot);
    END LOOP;

    INSERT INTO public.portfolio_daily_values (
        portfolio_id, user_id, utc_day, captured_at, starting_cash, total_value, valuation_complete
    ) VALUES (
        p_portfolio, p_user, p_day, p_captured_at, p_starting_cash, p_total_value, p_valuation_complete
    )
    ON CONFLICT ON CONSTRAINT uq_portfolio_daily_values_portfolio_day DO NOTHING
    RETURNING id INTO parent_id;
    IF NOT FOUND THEN
        RETURN false;
    END IF;

    IF jsonb_typeof(p_metals) IS DISTINCT FROM 'array' OR pg_column_size(p_metals)>4096 THEN
        RAISE EXCEPTION 'invalid daily metal payload' USING ERRCODE='23514';
    END IF;
    IF jsonb_array_length(p_metals)>3 OR jsonb_array_length(p_metals) <> (
        SELECT count(*) FROM public.holdings h JOIN public.coins c ON c.id=h.coin_id
        WHERE h.portfolio_id=p_portfolio AND h.user_id=p_user AND h.quantity>0
          AND c.asset_class='metal'
    ) THEN
        RAISE EXCEPTION 'daily metal payload does not cover the owned holdings' USING ERRCODE='23514';
    END IF;

    FOR entry IN SELECT jsonb_array_elements(p_metals) LOOP
        IF jsonb_typeof(entry)<>'object' OR NOT (entry ?& fields) OR entry-fields<>'{}'::jsonb THEN
            RAISE EXCEPTION 'invalid daily metal fact fields' USING ERRCODE='23514';
        END IF;
        IF EXISTS (
              SELECT 1 FROM jsonb_each(entry) AS item(key,value)
              CROSS JOIN LATERAL (VALUES (item.value #>> '{}')) AS wire(value)
              WHERE jsonb_typeof(item.value) NOT IN ('string','null')
                OR (wire.value IS NOT NULL AND CASE
                    WHEN item.key IN ('coin_id','observation_id','valuation_review_revision')
                        THEN wire.value !~ '^[1-9][0-9]{0,18}$'
                             OR (length(wire.value)=19 AND wire.value COLLATE "C">'9223372036854775807')
                    WHEN item.key IN ('quantity','cost_basis')
                        THEN wire.value !~ '^(0|[1-9][0-9]{0,11})([.][0-9]{1,8})?$'
                    WHEN item.key='unavailable_reason'
                        THEN wire.value NOT IN ('price_missing','price_expired','review_unavailable')
                    ELSE wire.value !~ '^-?(0|[1-9][0-9]{0,35})([.][0-9]{1,2})?$'
                END)
        ) THEN
            RAISE EXCEPTION 'invalid daily metal fact encoding' USING ERRCODE='23514';
        END IF;
        fact := jsonb_populate_record(NULL::public.portfolio_daily_metal_values, entry);
        IF NOT EXISTS (
            SELECT 1 FROM public.holdings h JOIN public.coins c ON c.id=h.coin_id
            WHERE h.portfolio_id=p_portfolio AND h.user_id=p_user AND h.coin_id=fact.coin_id
              AND h.quantity=fact.quantity AND h.cost_basis=fact.cost_basis
              AND c.asset_class='metal' AND c.symbol IN ('XAU','XAG','XPT')
        ) OR EXISTS (
            SELECT 1 FROM public.portfolio_daily_metal_values
            WHERE daily_value_id=parent_id AND coin_id=fact.coin_id
        ) OR (p_valuation_complete AND (
            fact.current_value IS NULL OR fact.current_value>p_total_value
            OR fact.allocation_percent IS NULL
        ))
          OR (NOT p_valuation_complete AND fact.allocation_percent IS NOT NULL)
        THEN
            RAISE EXCEPTION 'daily metal holding mismatch' USING ERRCODE='23514';
        END IF;

        IF fact.unavailable_reason IS NULL THEN
            SELECT o.price INTO price
            FROM public.metal_observations o JOIN public.coins c ON c.id=o.coin_id
            JOIN public.metal_source_reviews original ON original.revision=o.review_revision
            JOIN public.metal_source_reviews approved ON approved.revision=fact.valuation_review_revision
            WHERE o.id=fact.observation_id AND o.coin_id=fact.coin_id AND c.is_active
              AND NOT original.withdrawn AND NOT approved.withdrawn
              AND jsonb_typeof(original.scopes->c.symbol->'purposes')='array'
              AND original.scopes->c.symbol->'purposes' ?& ARRAY['display','valuation']
              AND jsonb_typeof(approved.scopes->c.symbol->'purposes')='array'
              AND approved.scopes->c.symbol->'purposes' ?& ARRAY['display','valuation']
              AND approved.revision=(SELECT max(revision) FROM public.metal_source_reviews)
              AND approved.reviewed_at<=p_captured_at AND p_captured_at<approved.valid_until
              AND o.published_at<=p_captured_at AND p_captured_at<o.valid_until
              AND NOT EXISTS (
                  SELECT 1 FROM public.metal_observations newer
                  WHERE newer.coin_id=o.coin_id AND newer.price_date>o.price_date
                    AND newer.published_at<=p_captured_at
              );
            IF NOT FOUND THEN
                RAISE EXCEPTION 'daily metal valuation authority mismatch' USING ERRCODE='23514';
            END IF;
            gross := fact.quantity*price;
            gain := gross-fact.cost_basis;
            -- Work in hundredths and compare the exact rational remainder
            -- before rounding. PostgreSQL round(numeric) uses a different tie rule.
            SELECT array_agg(sign(numerator) * (whole + CASE
                       WHEN twice_remainder>denominator
                            OR (twice_remainder=denominator AND mod(whole,2)=1)
                       THEN 1 ELSE 0 END) / 100 ORDER BY position)
            INTO expected
            FROM (VALUES
                (1, gross*100, 1::numeric),
                (2, gain*100, 1::numeric),
                (3, gain*10000, nullif(fact.cost_basis,0))
            ) AS amount(position,numerator,denominator)
            CROSS JOIN LATERAL (
                VALUES (div(abs(numerator),denominator), 2*mod(abs(numerator),denominator))
            ) AS rounded(whole,twice_remainder);
            IF ARRAY[fact.current_value,fact.unrealized_pl,fact.unrealized_pl_percent]
                IS DISTINCT FROM expected THEN
                RAISE EXCEPTION 'daily metal amount mismatch' USING ERRCODE='23514';
            END IF;
        END IF;

        fact.daily_value_id := parent_id;
        INSERT INTO public.portfolio_daily_metal_values SELECT (fact).*;
    END LOOP;
    RETURN true;
END $capture$;

REVOKE ALL ON FUNCTION public.append_portfolio_daily_value(
    bigint,bigint,date,timestamptz,numeric,numeric,boolean,jsonb
) FROM PUBLIC, birja_app, birja_scheduler, birja_action_operator;
