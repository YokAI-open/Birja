-- Fixed bond records extend the existing portfolio ledger. Source publication is separate.
ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_class_known;
ALTER TABLE public.coins DROP CONSTRAINT ck_coins_asset_kraken_mapping;
ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_class_known
 CHECK (asset_class IN ('crypto', 'stock', 'bond'));
ALTER TABLE public.coins ADD CONSTRAINT ck_coins_asset_kraken_mapping
 CHECK ((asset_class = 'crypto' AND kraken_pair IS NOT NULL)
     OR (asset_class IN ('stock', 'bond') AND kraken_pair IS NULL));

CREATE TABLE public.bond_issues (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    issue_key TEXT NOT NULL,
    coin_id BIGINT NOT NULL,
    category TEXT NOT NULL,
    issuer TEXT NOT NULL,
    display_identifier TEXT,
    active_input_version_id BIGINT,
    CONSTRAINT pk_bond_issues PRIMARY KEY (id),
    CONSTRAINT uq_bond_issues_id_coin UNIQUE (id, coin_id),
    CONSTRAINT ck_bond_issues_issue_key_format CHECK (issue_key ~ '^[a-z0-9][a-z0-9-]{0,62}$'),
    CONSTRAINT ck_bond_issues_category_known CHECK (category IN ('treasury', 'corporate')),
    CONSTRAINT ck_bond_issues_issuer_length CHECK (length(btrim(issuer)) BETWEEN 1 AND 128),
    CONSTRAINT ck_bond_issues_display_identifier_length CHECK (display_identifier IS NULL OR length(btrim(display_identifier)) BETWEEN 1 AND 80),
    CONSTRAINT uq_bond_issues_issue_key UNIQUE (issue_key),
    CONSTRAINT uq_bond_issues_coin_id UNIQUE (coin_id),
    CONSTRAINT fk_bond_issues_coin_id_coins FOREIGN KEY(coin_id) REFERENCES public.coins (id)
);

CREATE TABLE public.bond_input_versions (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    issue_id BIGINT NOT NULL,
    digest TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    terms_revision TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_version TEXT NOT NULL,
    observed_on DATE NOT NULL,
    model_version TEXT NOT NULL,
    calendar_version TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    payload JSONB NOT NULL,
    CONSTRAINT pk_bond_input_versions PRIMARY KEY (id),
    CONSTRAINT uq_bond_input_versions_id_issue UNIQUE (id, issue_id),
    CONSTRAINT uq_bond_input_versions_issue_digest UNIQUE (issue_id, digest),
    CONSTRAINT ck_bond_input_versions_digest_format CHECK (digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_bond_input_versions_source_digest_format CHECK (source_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_bond_input_versions_terms_revision_format CHECK (terms_revision ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_bond_input_versions_payload_object CHECK (jsonb_typeof(payload) = 'object'),
    CONSTRAINT fk_bond_input_versions_issue_id_bond_issues FOREIGN KEY(issue_id) REFERENCES public.bond_issues (id)
);

CREATE TABLE public.bond_fill_facts (
    trade_id BIGINT NOT NULL,
    portfolio_id BIGINT NOT NULL,
    coin_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    issue_id BIGINT NOT NULL,
    input_version_id BIGINT NOT NULL,
    confirmation_digest TEXT NOT NULL,
    executed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    clean_per_100 NUMERIC NOT NULL,
    accrued_per_100 NUMERIC NOT NULL,
    dirty_per_100 NUMERIC NOT NULL,
    cash_before NUMERIC(20, 8) NOT NULL,
    cash_after NUMERIC(20, 8) NOT NULL,
    face_before NUMERIC(20, 8) NOT NULL,
    face_after NUMERIC(20, 8) NOT NULL,
    basis_before NUMERIC(20, 8) NOT NULL,
    basis_after NUMERIC(20, 8) NOT NULL,
    CONSTRAINT pk_bond_fill_facts PRIMARY KEY (trade_id),
    CONSTRAINT fk_bond_fill_facts_trade_identity FOREIGN KEY(trade_id, portfolio_id, coin_id, user_id) REFERENCES public.trades (id, portfolio_id, coin_id, user_id),
    CONSTRAINT fk_bond_fill_facts_issue_coin FOREIGN KEY(issue_id, coin_id) REFERENCES public.bond_issues (id, coin_id),
    CONSTRAINT fk_bond_fill_facts_input_issue FOREIGN KEY(input_version_id, issue_id) REFERENCES public.bond_input_versions (id, issue_id),
    CONSTRAINT ck_bond_fill_facts_confirmation_digest_format CHECK (confirmation_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_bond_fill_facts_unit_economics CHECK (clean_per_100 > 0 AND clean_per_100 < 1e14 AND accrued_per_100 >= 0 AND dirty_per_100 > 0 AND dirty_per_100 < 1e14 AND abs(dirty_per_100 - clean_per_100 - accrued_per_100) < 1e-48),
    CONSTRAINT ck_bond_fill_facts_cash_balances CHECK (cash_before >= 0 AND cash_before < 1e12 AND cash_after >= 0 AND cash_after < 1e12 AND cash_before = round(cash_before, 2) AND cash_after = round(cash_after, 2)),
    CONSTRAINT ck_bond_fill_facts_face_balances CHECK (face_before >= 0 AND face_before < 1e12 AND face_after >= 0 AND face_after < 1e12),
    CONSTRAINT ck_bond_fill_facts_cost_basis CHECK (basis_before >= 0 AND basis_before < 1e12 AND basis_after >= 0 AND basis_after < 1e12 AND basis_before = round(basis_before, 2) AND basis_after = round(basis_after, 2) AND (face_before > 0 OR basis_before = 0) AND (face_after > 0 OR basis_after = 0))
);

ALTER TABLE public.bond_issues ADD CONSTRAINT fk_bond_issues_active_input FOREIGN KEY(active_input_version_id, id) REFERENCES public.bond_input_versions (id, issue_id);

CREATE INDEX ix_bond_fill_facts_input_issue ON public.bond_fill_facts (input_version_id, issue_id);

CREATE INDEX ix_bond_fill_facts_issue_coin ON public.bond_fill_facts (issue_id, coin_id);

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
     IF kind='bond' THEN
       RAISE EXCEPTION 'bond records are immutable' USING ERRCODE='23514';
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
 IF kind IN ('crypto', 'bond') AND f.trade_id IS NULL AND m.id IS NULL THEN RETURN NULL; END IF;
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

CREATE FUNCTION public.check_bond_issue_identity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
BEGIN
 IF TG_OP='UPDATE' AND (
   NEW.id<>OLD.id OR NEW.issue_key<>OLD.issue_key OR NEW.coin_id<>OLD.coin_id
   OR NEW.category<>OLD.category
 ) THEN
   RAISE EXCEPTION 'bond issue identity is immutable' USING ERRCODE='23514';
 END IF;
 IF NOT EXISTS (SELECT FROM public.coins WHERE id=NEW.coin_id AND asset_class='bond') THEN
   RAISE EXCEPTION 'bond issue requires bond registry coin' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $guard$;

CREATE FUNCTION public.reject_bond_evidence_mutation() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
BEGIN
 RAISE EXCEPTION 'bond evidence is immutable' USING ERRCODE='23514';
END $guard$;

CREATE FUNCTION public.check_bond_fill_integrity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $guard$
DECLARE
 fill_id bigint;
 trade public.trades%ROWTYPE;
 facts public.bond_fill_facts%ROWTYPE;
 gross numeric;
 cents numeric;
BEGIN
 IF TG_TABLE_NAME='trades' THEN
   IF NOT EXISTS (SELECT FROM public.coins WHERE id=NEW.coin_id AND asset_class='bond') THEN
     RETURN NULL;
   END IF;
   fill_id:=NEW.id;
 ELSE
   fill_id:=NEW.trade_id;
 END IF;
 SELECT * INTO trade FROM public.trades WHERE id=fill_id;
 SELECT * INTO facts FROM public.bond_fill_facts WHERE trade_id=fill_id;
 IF trade.id IS NULL OR facts.trade_id IS NULL
 OR NOT EXISTS (SELECT FROM public.coins WHERE id=trade.coin_id AND asset_class='bond')
 OR NOT EXISTS (
   SELECT FROM public.accounts
   WHERE id=trade.portfolio_id AND user_id=trade.user_id AND closed_at IS NULL
 )
 OR trade.input_kind<>'quantity' OR trade.input_value<>trade.quantity OR trade.fee<>0
 OR trade.created_at<>facts.executed_at OR trade.cash_after<>facts.cash_after
 OR facts.cash_before+trade.cash_delta<>facts.cash_after
 OR facts.face_before+(CASE WHEN trade.side='buy' THEN trade.quantity ELSE -trade.quantity END)
    <>facts.face_after
 THEN RAISE EXCEPTION 'bond fill integrity rejected' USING ERRCODE='23514'; END IF;

 -- The simulator rounds the unrounded dirty price exactly once, half-even.
 gross:=facts.dirty_per_100*trade.quantity*0.01;
 cents:=trunc(gross,2)+CASE WHEN mod(gross*100,1)>0.5 OR
   (mod(gross*100,1)=0.5 AND mod(trunc(gross*100),2)=1) THEN 0.01 ELSE 0 END;
 IF trade.cash_delta<>(CASE WHEN trade.side='buy' THEN -cents ELSE cents END) THEN
   RAISE EXCEPTION 'bond fill cash mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NULL;
END $guard$;

CREATE TRIGGER bond_issue_identity
 BEFORE INSERT OR UPDATE ON public.bond_issues
 FOR EACH ROW EXECUTE FUNCTION public.check_bond_issue_identity();
CREATE TRIGGER bond_input_is_immutable
 BEFORE UPDATE OR DELETE ON public.bond_input_versions
 FOR EACH ROW EXECUTE FUNCTION public.reject_bond_evidence_mutation();
CREATE TRIGGER bond_fill_is_immutable
 BEFORE UPDATE OR DELETE ON public.bond_fill_facts
 FOR EACH ROW EXECUTE FUNCTION public.reject_bond_evidence_mutation();
CREATE CONSTRAINT TRIGGER bond_trade_requires_facts
 AFTER INSERT ON public.trades DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION public.check_bond_fill_integrity();
CREATE CONSTRAINT TRIGGER bond_facts_require_trade
 AFTER INSERT ON public.bond_fill_facts DEFERRABLE INITIALLY DEFERRED
 FOR EACH ROW EXECUTE FUNCTION public.check_bond_fill_integrity();

REVOKE ALL ON FUNCTION public.check_bond_issue_identity(),
 public.reject_bond_evidence_mutation(), public.check_bond_fill_integrity()
 FROM PUBLIC,birja_app,birja_scheduler;
