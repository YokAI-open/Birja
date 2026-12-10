-- Add independent daily observations and retain exact settlement against the shared ledger.
ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_class_known;
ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_kraken_mapping;
ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_class_known
 CHECK (asset_class IN ('crypto', 'stock', 'bond', 'metal'));
ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_kraken_mapping
 CHECK ((asset_class = 'crypto' AND kraken_pair IS NOT NULL)
     OR (asset_class IN ('stock', 'bond') AND kraken_pair IS NULL)
     OR (asset_class = 'metal' AND kraken_pair IS NULL AND symbol IN ('XAU','XAG','XPT')));

CREATE TABLE public.metal_source_reviews (
    revision BIGINT CONSTRAINT pk_metal_source_reviews PRIMARY KEY,
    digest TEXT NOT NULL,
    source TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    basis TEXT NOT NULL,
    terms_url TEXT NOT NULL,
    license_url TEXT NOT NULL,
    attribution TEXT NOT NULL,
    reviewed_at TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL,
    withdrawn BOOLEAN NOT NULL,
    scopes JSONB NOT NULL,
    CONSTRAINT ck_metal_source_reviews_revision CHECK (revision > 0 AND digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_metal_source_reviews_exact_source CHECK (
        source = 'worldspotrate' AND endpoint = 'https://worldspotrate.com/api/data/metals-daily.csv'
        AND basis = 'utc_daily_composite_close' AND terms_url = 'https://worldspotrate.com/data/'
        AND license_url = 'https://creativecommons.org/licenses/by/4.0/'
        AND length(btrim(attribution)) BETWEEN 1 AND 512),
    CONSTRAINT ck_metal_source_reviews_validity CHECK (
        isfinite(reviewed_at) AND isfinite(valid_until) AND reviewed_at < valid_until),
    CONSTRAINT ck_metal_source_reviews_scopes CHECK (
        jsonb_typeof(scopes) = 'object' AND scopes ?& ARRAY['XAU','XAG','XPT']
        AND pg_column_size(scopes) <= 8192)
);

CREATE TABLE public.metal_observations (
    id BIGINT GENERATED ALWAYS AS IDENTITY CONSTRAINT pk_metal_observations PRIMARY KEY,
    coin_id BIGINT NOT NULL CONSTRAINT fk_metal_observations_coin_id_coins REFERENCES public.coins (id),
    price_date DATE NOT NULL,
    price NUMERIC NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    published_at TIMESTAMPTZ NOT NULL,
    next_publication_at TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL,
    review_revision BIGINT NOT NULL CONSTRAINT fk_metal_observations_review REFERENCES public.metal_source_reviews (revision),
    source TEXT NOT NULL,
    basis TEXT NOT NULL,
    terms_url TEXT NOT NULL,
    license_url TEXT NOT NULL,
    attribution TEXT NOT NULL,
    CONSTRAINT uq_metal_observations_id_coin UNIQUE (id, coin_id),
    CONSTRAINT uq_metal_observations_coin_date UNIQUE (coin_id, price_date),
    CONSTRAINT ck_metal_observations_exact_price CHECK (price > 0 AND price < 1e12 AND price = trunc(price, 8)),
    CONSTRAINT ck_metal_observations_calendar CHECK (
        isfinite(price_date) AND isfinite(observed_at) AND isfinite(published_at)
        AND observed_at = (price_date::timestamp AT TIME ZONE 'UTC')
        AND (published_at AT TIME ZONE 'UTC')::date = price_date + 1
        AND next_publication_at = ((price_date + 2)::timestamp AT TIME ZONE 'UTC')
        AND valid_until = observed_at + INTERVAL '52 hours')
);
CREATE INDEX ix_metal_observations_review ON public.metal_observations (review_revision);

CREATE TABLE public.metal_collection_slots (
    utc_day DATE NOT NULL,
    slot SMALLINT NOT NULL,
    review_revision BIGINT NOT NULL CONSTRAINT fk_metal_collection_slots_review REFERENCES public.metal_source_reviews (revision),
    reserved_at TIMESTAMPTZ NOT NULL,
    deadline TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    state TEXT NOT NULL,
    byte_count INTEGER,
    results JSONB,
    CONSTRAINT pk_metal_collection_slots PRIMARY KEY (utc_day, slot),
    CONSTRAINT ck_metal_collection_slots_window CHECK (
        isfinite(utc_day) AND isfinite(reserved_at) AND isfinite(deadline)
        AND (reserved_at AT TIME ZONE 'UTC')::date = utc_day
        AND CASE slot
            WHEN 1 THEN (reserved_at AT TIME ZONE 'UTC')::time >= TIME '00:15'
                    AND (reserved_at AT TIME ZONE 'UTC')::time < TIME '03:55'
            WHEN 2 THEN (reserved_at AT TIME ZONE 'UTC')::time >= TIME '03:55'
                    AND (reserved_at AT TIME ZONE 'UTC')::time < TIME '04:00'
            ELSE false END
        AND deadline > reserved_at AND deadline <= reserved_at + INTERVAL '5 seconds'
        AND deadline <= ((utc_day + TIME '04:00') AT TIME ZONE 'UTC')),
    CONSTRAINT ck_metal_collection_slots_state CHECK (
        (state = 'reserved' AND finished_at IS NULL AND byte_count IS NULL AND results IS NULL)
        OR (state IN ('complete','failed') AND finished_at IS NOT NULL
            AND isfinite(finished_at) AND finished_at >= reserved_at
            AND (byte_count IS NULL OR byte_count BETWEEN 0 AND 2097153)
            AND results IS NOT NULL AND jsonb_typeof(results) = 'object'
            AND pg_column_size(results) <= 2048))
);
CREATE INDEX ix_metal_collection_slots_review ON public.metal_collection_slots (review_revision);

CREATE TABLE public.metal_fill_facts (
    trade_id BIGINT CONSTRAINT pk_metal_fill_facts PRIMARY KEY,
    portfolio_id BIGINT NOT NULL,
    coin_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    observation_id BIGINT NOT NULL,
    confirmation_digest TEXT NOT NULL,
    executed_at TIMESTAMPTZ NOT NULL,
    cash_before NUMERIC(20,8) NOT NULL,
    cash_after NUMERIC(20,8) NOT NULL,
    quantity_before NUMERIC(20,8) NOT NULL,
    quantity_after NUMERIC(20,8) NOT NULL,
    basis_before NUMERIC(20,8) NOT NULL,
    basis_after NUMERIC(20,8) NOT NULL,
    CONSTRAINT fk_metal_fill_facts_trade_identity FOREIGN KEY (trade_id, portfolio_id, coin_id, user_id)
        REFERENCES public.trades (id, portfolio_id, coin_id, user_id),
    CONSTRAINT fk_metal_fill_facts_observation_coin FOREIGN KEY (observation_id, coin_id)
        REFERENCES public.metal_observations (id, coin_id),
    CONSTRAINT ck_metal_fill_facts_digest CHECK (confirmation_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_metal_fill_facts_cash CHECK (
        cash_before >= 0 AND cash_before < 1e12 AND cash_before = trunc(cash_before, 2)
        AND cash_after >= 0 AND cash_after < 1e12 AND cash_after = trunc(cash_after, 2)),
    CONSTRAINT ck_metal_fill_facts_quantity CHECK (
        quantity_before >= 0 AND quantity_before < 1e12 AND quantity_before = trunc(quantity_before, 3)
        AND quantity_after >= 0 AND quantity_after < 1e12 AND quantity_after = trunc(quantity_after, 3)),
    CONSTRAINT ck_metal_fill_facts_basis CHECK (
        basis_before >= 0 AND basis_before < 1e12 AND basis_before = trunc(basis_before, 2)
        AND basis_after >= 0 AND basis_after < 1e12 AND basis_after = trunc(basis_after, 2)
        AND (quantity_before > 0 OR basis_before = 0)
        AND (quantity_after > 0 OR basis_after = 0))
);
CREATE INDEX ix_metal_fill_facts_observation_coin ON public.metal_fill_facts (observation_id, coin_id);

CREATE OR REPLACE FUNCTION public.check_stock_fill_integrity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
DECLARE tid bigint; t public.trades%ROWTYPE; f public.stock_fill_facts%ROWTYPE;
 m public.stock_ownership_movements%ROWTYPE; root public.accounts%ROWTYPE; kind text; n numeric; expected_basis numeric;
BEGIN
 IF TG_WHEN='BEFORE' AND TG_OP='INSERT' THEN
   IF TG_TABLE_NAME='trades' THEN
     SELECT asset_class INTO kind FROM public.coins WHERE id=NEW.coin_id;
     IF kind='crypto' THEN RETURN NEW; END IF;
   END IF;
   SELECT * INTO root FROM public.accounts
     WHERE id=NEW.portfolio_id AND user_id=NEW.user_id;
   IF NOT FOUND OR root.closed_at IS NOT NULL THEN
     RAISE EXCEPTION 'stock portfolio unavailable' USING ERRCODE='23514';
   END IF;
   RETURN NEW;
 END IF;
 IF TG_WHEN='BEFORE' THEN
   IF TG_TABLE_NAME='trades' THEN
     SELECT asset_class INTO kind FROM public.coins WHERE id=OLD.coin_id;
     IF kind IN ('bond', 'metal') THEN
       RAISE EXCEPTION '% records are immutable', kind USING ERRCODE='23514';
     END IF;
     IF kind<>'stock' THEN
       IF TG_OP='UPDATE' THEN RETURN NEW; ELSE RETURN OLD; END IF;
     END IF;
   END IF;
   RAISE EXCEPTION 'stock records are immutable' USING ERRCODE='23514';
 END IF;
 IF TG_TABLE_NAME='trades' THEN tid:=NEW.id;
 ELSE tid:=NEW.trade_id; END IF;
 IF tid IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO t FROM public.trades WHERE id=tid;
 SELECT asset_class INTO kind FROM public.coins WHERE id=t.coin_id;
 SELECT * INTO f FROM public.stock_fill_facts WHERE trade_id=tid;
 SELECT * INTO m FROM public.stock_ownership_movements WHERE trade_id=tid;
 IF kind IN ('crypto', 'bond', 'metal') AND f.trade_id IS NULL AND m.id IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO root FROM public.accounts
   WHERE id=t.portfolio_id AND user_id=t.user_id;
 IF root.id IS NULL OR root.closed_at IS NOT NULL
 OR t.portfolio_id IS DISTINCT FROM f.portfolio_id
 OR t.portfolio_id IS DISTINCT FROM m.portfolio_id
 OR kind IS DISTINCT FROM 'stock' OR t.id IS NULL OR f.trade_id IS NULL OR m.id IS NULL
 OR f.coin_id<>t.coin_id OR f.user_id<>t.user_id OR m.coin_id<>t.coin_id OR m.user_id<>t.user_id
 OR m.cause_kind<>'fill' OR m.application_id IS NOT NULL
 OR t.input_kind<>'quantity' OR t.input_value<>t.quantity
 OR NOT(t.quantity>0 AND t.quantity<1e12 AND t.quantity=trunc(t.quantity))
 OR t.fee<>0 OR NOT(t.cash_after>=0 AND t.cash_after<1e12)
 OR t.exec_price<>(CASE WHEN t.side='buy' THEN f.ask ELSE f.bid END)
 OR t.price_as_of<>f.event_at
 OR m.quantity<>(CASE WHEN t.side='buy' THEN t.quantity ELSE -t.quantity END)
 OR m.after_quantity<>f.held_after
 THEN RAISE EXCEPTION 'stock fill integrity rejected' USING ERRCODE='23514'; END IF;
 -- PostgreSQL round(numeric) ties away from zero; accounting uses half-even.
 n:=t.quantity*t.exec_price;
 n:=trunc(n,2)+CASE WHEN mod(n*100,1)>0.5 OR
   (mod(n*100,1)=0.5 AND mod(trunc(n*100),2)=1) THEN 0.01 ELSE 0 END;
 IF t.cash_delta<>(CASE WHEN t.side='buy' THEN -n ELSE n END)
 OR t.mid_price<>trunc(f.exact_mid,8)+(CASE WHEN mod(f.exact_mid*1e8,1)>0.5 OR
   (mod(f.exact_mid*1e8,1)=0.5 AND mod(trunc(f.exact_mid*1e8),2)=1)
   THEN 0.00000001 ELSE 0 END)
 THEN RAISE EXCEPTION 'stock fill integrity money mismatch' USING ERRCODE='23514'; END IF;
 IF t.side='buy' THEN expected_basis:=m.before_basis-t.cash_delta;
 ELSIF m.after_quantity=0 THEN expected_basis:=0;
 ELSE
   n:=m.before_basis*t.quantity/m.before_quantity;
   expected_basis:=m.before_basis-trunc(n,2)-CASE WHEN mod(n*100,1)>0.5 OR
     (mod(n*100,1)=0.5 AND mod(trunc(n*100),2)=1) THEN 0.01 ELSE 0 END;
 END IF;
 IF m.after_basis<>expected_basis THEN
   RAISE EXCEPTION 'stock fill integrity basis mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $guard$;

CREATE FUNCTION public.reject_metal_evidence_mutation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
BEGIN
 RAISE EXCEPTION 'metal evidence is immutable' USING ERRCODE='23514';
END $guard$;

CREATE FUNCTION public.check_metal_observation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
BEGIN
 IF NOT EXISTS (SELECT FROM public.coins WHERE id=NEW.coin_id AND asset_class='metal')
 OR NOT EXISTS (
   SELECT FROM public.metal_source_reviews r
   WHERE r.revision=NEW.review_revision AND NOT r.withdrawn
     AND r.reviewed_at<=NEW.published_at AND NEW.published_at<r.valid_until
     AND (r.source, r.basis, r.terms_url, r.license_url, r.attribution) =
         (NEW.source, NEW.basis, NEW.terms_url, NEW.license_url, NEW.attribution)
 ) THEN
   RAISE EXCEPTION 'metal observation authority mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $guard$;

CREATE FUNCTION public.check_metal_collection_transition() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.state<>'reserved' THEN
     RAISE EXCEPTION 'metal collection must be reserved before completion' USING ERRCODE='23514';
   END IF;
 ELSIF (
   OLD.state<>'reserved' OR NEW.state='reserved'
   OR (OLD.utc_day, OLD.slot, OLD.review_revision, OLD.reserved_at, OLD.deadline)
      IS DISTINCT FROM (NEW.utc_day, NEW.slot, NEW.review_revision, NEW.reserved_at, NEW.deadline)
 ) THEN
   RAISE EXCEPTION 'metal collection reservation cannot be reused' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $guard$;

CREATE FUNCTION public.check_metal_fill_integrity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
DECLARE
 fill_id bigint;
 trade public.trades%ROWTYPE;
 facts public.metal_fill_facts%ROWTYPE;
 observation public.metal_observations%ROWTYPE;
 gross numeric;
 cents numeric;
 sold_basis_cents numeric;
 sold_basis_remainder numeric;
 expected_basis numeric;
BEGIN
 IF TG_TABLE_NAME='trades' THEN
   IF NOT EXISTS (SELECT FROM public.coins WHERE id=NEW.coin_id AND asset_class='metal') THEN
     RETURN NULL;
   END IF;
   fill_id:=NEW.id;
 ELSE
   fill_id:=NEW.trade_id;
 END IF;
 SELECT * INTO trade FROM public.trades WHERE id=fill_id;
 SELECT * INTO facts FROM public.metal_fill_facts WHERE trade_id=fill_id;
 SELECT * INTO observation FROM public.metal_observations WHERE id=facts.observation_id;
 IF trade.id IS NULL OR facts.trade_id IS NULL OR observation.id IS NULL
 OR NOT EXISTS (SELECT FROM public.coins WHERE id=trade.coin_id AND asset_class='metal')
 OR NOT EXISTS (
   SELECT FROM public.accounts
   WHERE id=trade.portfolio_id AND user_id=trade.user_id AND closed_at IS NULL
 )
 OR trade.input_kind<>'quantity' OR trade.input_value<>trade.quantity OR trade.fee<>0
 OR NOT (trade.quantity>0 AND trade.quantity<1e12 AND trade.quantity=trunc(trade.quantity,3))
 OR trade.created_at<>facts.executed_at OR trade.cash_after<>facts.cash_after
 OR NOT isfinite(facts.executed_at)
 OR facts.executed_at<observation.published_at OR facts.executed_at>=observation.valid_until
 OR trade.price_as_of<>observation.observed_at
 OR trade.mid_price<>observation.price OR trade.exec_price<>observation.price
 OR facts.cash_before+trade.cash_delta<>facts.cash_after
 OR facts.quantity_before+(CASE WHEN trade.side='buy' THEN trade.quantity ELSE -trade.quantity END)
    <>facts.quantity_after
 THEN RAISE EXCEPTION 'metal fill integrity rejected' USING ERRCODE='23514'; END IF;

 gross:=observation.price*trade.quantity;
 cents:=trunc(gross,2)+CASE WHEN mod(gross*100,1)>0.5 OR
   (mod(gross*100,1)=0.5 AND mod(trunc(gross*100),2)=1) THEN 0.01 ELSE 0 END;
 IF cents<=0 OR trade.cash_delta<>(CASE WHEN trade.side='buy' THEN -cents ELSE cents END) THEN
   RAISE EXCEPTION 'metal fill cash mismatch' USING ERRCODE='23514';
 END IF;
 IF trade.side='buy' THEN expected_basis:=facts.basis_before+cents;
 ELSIF facts.quantity_after=0 THEN expected_basis:=0;
 ELSE
   gross:=facts.basis_before*100*trade.quantity;
   sold_basis_cents:=div(gross,facts.quantity_before);
   sold_basis_remainder:=mod(gross,facts.quantity_before);
   expected_basis:=facts.basis_before-sold_basis_cents*0.01-CASE
     WHEN sold_basis_remainder*2>facts.quantity_before OR
       (sold_basis_remainder*2=facts.quantity_before AND mod(sold_basis_cents,2)=1)
     THEN 0.01 ELSE 0 END;
 END IF;
 IF facts.basis_after<>expected_basis THEN
   RAISE EXCEPTION 'metal fill basis mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $guard$;

CREATE TRIGGER metal_review_is_immutable
 BEFORE UPDATE OR DELETE ON public.metal_source_reviews
 FOR EACH ROW EXECUTE FUNCTION public.reject_metal_evidence_mutation();
CREATE TRIGGER metal_observation_authority
 BEFORE INSERT ON public.metal_observations
 FOR EACH ROW EXECUTE FUNCTION public.check_metal_observation();
CREATE TRIGGER metal_observation_is_immutable
 BEFORE UPDATE OR DELETE ON public.metal_observations
 FOR EACH ROW EXECUTE FUNCTION public.reject_metal_evidence_mutation();
CREATE TRIGGER metal_slot_transition
 BEFORE INSERT OR UPDATE ON public.metal_collection_slots
 FOR EACH ROW EXECUTE FUNCTION public.check_metal_collection_transition();
CREATE TRIGGER metal_slot_cannot_delete
 BEFORE DELETE ON public.metal_collection_slots
 FOR EACH ROW EXECUTE FUNCTION public.reject_metal_evidence_mutation();
CREATE TRIGGER metal_facts_are_immutable
 BEFORE UPDATE OR DELETE ON public.metal_fill_facts
 FOR EACH ROW EXECUTE FUNCTION public.reject_metal_evidence_mutation();
CREATE CONSTRAINT TRIGGER metal_trade_requires_facts
 AFTER INSERT ON public.trades DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION public.check_metal_fill_integrity();
CREATE CONSTRAINT TRIGGER metal_facts_require_trade
 AFTER INSERT ON public.metal_fill_facts DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION public.check_metal_fill_integrity();

REVOKE ALL ON FUNCTION public.check_metal_observation(),
 public.check_metal_fill_integrity(), public.check_metal_collection_transition(),
 public.reject_metal_evidence_mutation() FROM PUBLIC,birja_app,birja_scheduler;
