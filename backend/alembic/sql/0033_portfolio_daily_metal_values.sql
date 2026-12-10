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
