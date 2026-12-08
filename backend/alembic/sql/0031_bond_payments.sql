-- Retain accepted terms, stable obligations and virtual cash evidence separately from quote inputs.
CREATE TABLE public.bond_contract_reviews (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    issue_id BIGINT NOT NULL,
    terms_revision TEXT NOT NULL,
    schedule_fingerprint TEXT NOT NULL,
    source_id TEXT NOT NULL,
    source_version TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    review_scope TEXT NOT NULL,
    verified_at TIMESTAMPTZ NOT NULL,
    valid_until TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL,
    evidence JSONB NOT NULL,
    CONSTRAINT pk_bond_contract_reviews PRIMARY KEY (id),
    CONSTRAINT uq_bond_contract_reviews_id_issue UNIQUE (id, issue_id),
    CONSTRAINT fk_bond_contract_reviews_issue FOREIGN KEY (issue_id) REFERENCES public.bond_issues (id),
    CONSTRAINT ck_bond_contract_reviews_digests CHECK (
       terms_revision ~ '^[0-9a-f]{64}$' AND schedule_fingerprint ~ '^[0-9a-f]{64}$'
       AND source_digest ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_bond_contract_reviews_source CHECK (
       length(btrim(source_id)) >= 1 AND length(btrim(source_id)) <= 128
       AND length(btrim(source_version)) >= 1 AND length(btrim(source_version)) <= 128
       AND length(btrim(review_scope)) >= 1 AND length(btrim(review_scope)) <= 128),
    CONSTRAINT ck_bond_contract_reviews_validity CHECK (
       isfinite(verified_at) AND isfinite(valid_until) AND verified_at < valid_until),
    CONSTRAINT ck_bond_contract_reviews_objects CHECK (
       jsonb_typeof(payload) = 'object' AND jsonb_typeof(evidence) = 'object')
);
CREATE INDEX ix_bond_contract_reviews_issue_verified
 ON public.bond_contract_reviews (issue_id, verified_at DESC, id DESC);

CREATE TABLE public.bond_contract_heads (
    issue_id BIGINT,
    review_id BIGINT,
    hold_review_id BIGINT,
    hold_reason TEXT,
    changed_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_bond_contract_heads PRIMARY KEY (issue_id),
    CONSTRAINT fk_bond_contract_heads_issue FOREIGN KEY (issue_id) REFERENCES public.bond_issues (id),
    CONSTRAINT fk_bond_contract_heads_review FOREIGN KEY (review_id, issue_id)
       REFERENCES public.bond_contract_reviews (id, issue_id),
    CONSTRAINT fk_bond_contract_heads_hold_review FOREIGN KEY (hold_review_id, issue_id)
       REFERENCES public.bond_contract_reviews (id, issue_id),
    CONSTRAINT ck_bond_contract_heads_state CHECK (
       isfinite(changed_at) AND (
          (review_id IS NOT NULL AND hold_review_id IS NULL AND hold_reason IS NULL)
          OR (hold_review_id IS NOT NULL AND hold_reason IS NOT NULL
              AND length(btrim(hold_reason)) BETWEEN 1 AND 128)))
);

CREATE TABLE public.bond_obligations (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    issue_id BIGINT NOT NULL,
    review_id BIGINT NOT NULL,
    kind TEXT NOT NULL,
    nominal_on DATE NOT NULL,
    due_on DATE NOT NULL,
    cutoff_at TIMESTAMPTZ NOT NULL,
    payable_at TIMESTAMPTZ NOT NULL,
    coupon_percent NUMERIC,
    CONSTRAINT pk_bond_obligations PRIMARY KEY (id),
    CONSTRAINT uq_bond_obligations_slot UNIQUE (issue_id, kind, nominal_on),
    CONSTRAINT uq_bond_obligations_receipt_identity UNIQUE (id, issue_id, kind, due_on),
    CONSTRAINT fk_bond_obligations_review FOREIGN KEY (review_id, issue_id)
       REFERENCES public.bond_contract_reviews (id, issue_id),
    CONSTRAINT ck_bond_obligations_dates CHECK (
       isfinite(nominal_on) AND isfinite(due_on) AND due_on >= nominal_on
       AND isfinite(cutoff_at) AND isfinite(payable_at) AND cutoff_at <= payable_at
       AND (payable_at AT TIME ZONE 'America/New_York')::date = due_on),
    CONSTRAINT ck_bond_obligations_rate CHECK (
       (kind = 'coupon' AND coupon_percent IS NOT NULL AND coupon_percent > 0 AND coupon_percent < 100)
       OR (kind = 'principal' AND coupon_percent IS NULL))
);
CREATE UNIQUE INDEX uq_bond_obligations_principal ON public.bond_obligations (issue_id)
 WHERE kind = 'principal';
CREATE INDEX ix_bond_obligations_due ON public.bond_obligations (due_on, issue_id, id);
CREATE INDEX ix_bond_obligations_review ON public.bond_obligations (review_id, issue_id);

ALTER TABLE public.bond_fill_facts ADD CONSTRAINT uq_bond_fill_facts_cutoff_identity
 UNIQUE (trade_id, issue_id, portfolio_id, user_id);
CREATE INDEX ix_bond_fill_facts_cutoff ON public.bond_fill_facts
 (issue_id, portfolio_id, user_id, executed_at DESC, trade_id DESC) INCLUDE (face_after);

CREATE TABLE public.bond_payment_receipts (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    obligation_id BIGINT NOT NULL,
    issue_id BIGINT NOT NULL,
    review_id BIGINT NOT NULL,
    portfolio_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    kind TEXT NOT NULL,
    effective_on DATE NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    cutoff_fill_id BIGINT,
    credited_face NUMERIC(20, 8) NOT NULL,
    amount NUMERIC(20, 8) NOT NULL,
    cash_before NUMERIC(20, 8) NOT NULL,
    cash_after NUMERIC(20, 8) NOT NULL,
    face_before NUMERIC(20, 8) NOT NULL,
    face_after NUMERIC(20, 8) NOT NULL,
    basis_before NUMERIC(20, 8) NOT NULL,
    basis_after NUMERIC(20, 8) NOT NULL,
    CONSTRAINT pk_bond_payment_receipts PRIMARY KEY (id),
    CONSTRAINT uq_bond_payment_receipts_obligation UNIQUE (portfolio_id, obligation_id),
    CONSTRAINT fk_bond_payment_receipts_obligation FOREIGN KEY (obligation_id, issue_id, kind, effective_on)
       REFERENCES public.bond_obligations (id, issue_id, kind, due_on),
    CONSTRAINT fk_bond_payment_receipts_review FOREIGN KEY (review_id, issue_id)
       REFERENCES public.bond_contract_reviews (id, issue_id),
    CONSTRAINT fk_bond_payment_receipts_account FOREIGN KEY (portfolio_id, user_id)
       REFERENCES public.accounts (id, user_id),
    CONSTRAINT fk_bond_payment_receipts_cutoff FOREIGN KEY (cutoff_fill_id, issue_id, portfolio_id, user_id)
       REFERENCES public.bond_fill_facts (trade_id, issue_id, portfolio_id, user_id),
    CONSTRAINT ck_bond_payment_receipts_time CHECK (isfinite(recorded_at)),
    CONSTRAINT ck_bond_payment_receipts_cash CHECK (
       amount > 0 AND amount = round(amount, 2)
       AND cash_before >= 0 AND cash_before = round(cash_before, 2)
       AND cash_after = cash_before + amount AND cash_after < 1e12),
    CONSTRAINT ck_bond_payment_receipts_holding CHECK (
       credited_face > 0 AND credited_face < 1e12
       AND face_before >= 0 AND face_before < 1e12 AND face_after >= 0 AND face_after < 1e12
       AND basis_before >= 0 AND basis_before < 1e12 AND basis_before = round(basis_before, 2)
       AND basis_after >= 0 AND basis_after < 1e12 AND basis_after = round(basis_after, 2)
       AND (face_before > 0 OR basis_before = 0) AND (face_after > 0 OR basis_after = 0)),
    CONSTRAINT ck_bond_payment_receipts_effect CHECK (
       (kind = 'coupon' AND cutoff_fill_id IS NOT NULL AND face_before = face_after
         AND basis_before = basis_after)
       OR (kind = 'principal' AND cutoff_fill_id IS NULL AND credited_face = face_before
         AND amount = credited_face AND face_after = 0 AND basis_after = 0))
);
CREATE INDEX ix_bond_payment_receipts_history ON public.bond_payment_receipts
 (portfolio_id, user_id, effective_on DESC, id DESC);
CREATE INDEX ix_bond_payment_receipts_group ON public.bond_payment_receipts
 (issue_id, portfolio_id, effective_on, id);

CREATE TRIGGER bond_contract_review_is_immutable
 BEFORE UPDATE OR DELETE ON public.bond_contract_reviews
 FOR EACH ROW EXECUTE FUNCTION public.reject_bond_evidence_mutation();
CREATE TRIGGER bond_obligation_is_immutable
 BEFORE UPDATE OR DELETE ON public.bond_obligations
 FOR EACH ROW EXECUTE FUNCTION public.reject_bond_evidence_mutation();
CREATE TRIGGER bond_payment_receipt_is_immutable
 BEFORE UPDATE OR DELETE ON public.bond_payment_receipts
 FOR EACH ROW EXECUTE FUNCTION public.reject_bond_evidence_mutation();


-- Shared read inputs. The wrappers control whether roots are broad, caller-scoped or locked.
CREATE FUNCTION public.bond_payment_read(
    root_ids BIGINT[], issue_filter BIGINT, snapshot_at TIMESTAMPTZ, due_only BOOLEAN
) RETURNS TABLE (
    portfolio_id BIGINT, issue_id BIGINT, obligation_id BIGINT, kind TEXT, nominal_on DATE,
    due_on DATE, cutoff_at TIMESTAMPTZ, payable_at TIMESTAMPTZ, status TEXT, amount NUMERIC,
    credited_face NUMERIC, cutoff_fill_id BIGINT, receipt_id BIGINT, review_id BIGINT
)
LANGUAGE sql STABLE SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $payments$
    WITH roots AS (
        SELECT a.id, a.user_id FROM public.accounts a
        WHERE a.closed_at IS NULL AND ($1 IS NULL OR a.id = ANY ($1))
    ), positions AS (
        -- Retained fills cover sellers who held at cutoff; holdings cover outstanding par.
        SELECT f.portfolio_id, f.issue_id, f.user_id
        FROM roots a JOIN public.bond_fill_facts f ON (f.portfolio_id,f.user_id) = (a.id,a.user_id)
        WHERE ($2 IS NULL OR f.issue_id = $2) AND f.executed_at < $3
        UNION
        SELECT h.portfolio_id, b.id, h.user_id
        FROM roots a JOIN public.holdings h ON (h.portfolio_id,h.user_id) = (a.id,a.user_id)
        JOIN public.bond_issues b ON b.coin_id = h.coin_id
        WHERE ($2 IS NULL OR b.id = $2) AND h.quantity > 0
    ), evidence AS (
        SELECT p.portfolio_id, p.issue_id, o.id AS obligation_id, o.kind, o.nominal_on, o.due_on,
            o.cutoff_at, o.payable_at, o.coupon_percent,
            head.hold_review_id, head.changed_at, current_review.id AS review_id,
            current_review.verified_at, current_review.valid_until,
            first_review.schedule_fingerprint = current_review.schedule_fingerprint AS same_schedule,
            h.quantity, h.cost_basis, f.trade_id, f.face_after, f.basis_after,
            r.id AS receipt_id, r.amount AS posted_amount, r.credited_face AS posted_face,
            r.cutoff_fill_id AS posted_cutoff_fill_id, r.review_id AS posted_review_id
        FROM positions p
        JOIN public.bond_issues b ON b.id = p.issue_id
        JOIN public.bond_obligations o ON o.issue_id = p.issue_id
            AND o.cutoff_at <= $3 AND ((o.kind = 'coupon' AND NOT $4) OR o.payable_at <= $3)
        JOIN public.bond_contract_reviews first_review ON first_review.id = o.review_id
        LEFT JOIN public.bond_contract_heads head ON head.issue_id = p.issue_id
        LEFT JOIN public.bond_contract_reviews current_review ON current_review.id = head.review_id
        LEFT JOIN public.holdings h ON (h.portfolio_id,h.coin_id,h.user_id) =
            (p.portfolio_id,b.coin_id,p.user_id) AND o.kind = 'principal'
        LEFT JOIN LATERAL (
            SELECT f.trade_id, f.face_after, f.basis_after FROM public.bond_fill_facts f
            WHERE (f.issue_id,f.portfolio_id,f.user_id) = (p.issue_id,p.portfolio_id,p.user_id)
                AND f.executed_at < CASE WHEN o.kind = 'coupon' THEN o.cutoff_at ELSE $3 END
            ORDER BY f.executed_at DESC, f.trade_id DESC LIMIT 1
        ) f ON TRUE
        LEFT JOIN public.bond_payment_receipts r ON (r.portfolio_id,r.obligation_id) =
            (p.portfolio_id,o.id) AND r.recorded_at <= $3
    ), amounts AS (
        SELECT e.*,
            CASE WHEN e.kind = 'coupon' THEN e.face_after ELSE e.quantity END AS eligible_face,
            CASE WHEN e.kind = 'coupon' THEN e.face_after * e.coupon_percent * 0.005
                ELSE e.quantity END AS raw_amount
        FROM evidence e
    ), rounded AS (
        SELECT a.*, trunc(a.raw_amount,2) + CASE
            WHEN mod(a.raw_amount * 100,1) > 0.5
              OR (mod(a.raw_amount * 100,1) = 0.5 AND mod(trunc(a.raw_amount * 100),2) = 1)
            THEN 0.01 ELSE 0 END AS cents
        FROM amounts a
    ), classified AS (
        SELECT v.*, CASE
            WHEN v.receipt_id IS NOT NULL THEN 'posted'
            WHEN v.kind = 'coupon' AND COALESCE(v.eligible_face,0) = 0 THEN 'ineligible'
            WHEN v.kind = 'principal' AND COALESCE(v.quantity,0) = 0
                AND COALESCE(v.face_after,0) = 0 THEN 'ineligible'
            WHEN v.hold_review_id IS NOT NULL THEN 'held'
            WHEN v.same_schedule IS DISTINCT FROM TRUE OR v.changed_at > $3
                OR v.verified_at > $3 OR v.valid_until <= $3 THEN 'unavailable'
            WHEN v.kind = 'principal' AND (v.quantity IS DISTINCT FROM v.face_after
                OR v.cost_basis IS DISTINCT FROM v.basis_after OR v.cost_basis <= 0
                OR v.quantity <> v.cents) THEN 'inconsistent'
            WHEN v.cents <= 0 THEN 'ineligible'
            WHEN v.cents >= 1e12 THEN 'inconsistent'
            ELSE 'pending' END AS effect_status
        FROM rounded v
    )
    SELECT e.portfolio_id, e.issue_id, e.obligation_id, e.kind, e.nominal_on, e.due_on, e.cutoff_at,
        e.payable_at, e.effect_status,
        CASE e.effect_status WHEN 'posted' THEN e.posted_amount WHEN 'pending' THEN e.cents END,
        COALESCE(e.posted_face,e.eligible_face),
        CASE WHEN e.kind = 'coupon' THEN COALESCE(e.posted_cutoff_fill_id,e.trade_id) END,
        e.receipt_id, COALESCE(e.posted_review_id,e.review_id)
    FROM classified e
$payments$;

CREATE FUNCTION public.bond_payment_entitlements(portfolio_ids BIGINT[], snapshot_at TIMESTAMPTZ)
RETURNS TABLE (
    portfolio_id BIGINT, issue_id BIGINT, obligation_id BIGINT, kind TEXT, nominal_on DATE,
    due_on DATE, cutoff_at TIMESTAMPTZ, payable_at TIMESTAMPTZ, status TEXT, amount NUMERIC,
    credited_face NUMERIC, cutoff_fill_id BIGINT, receipt_id BIGINT, review_id BIGINT
)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $payments$
BEGIN
    -- App callers obtain the IDs from the existing owned active portfolio query.
    IF cardinality($1) BETWEEN 1 AND 100 AND isfinite($2) THEN
        RETURN QUERY SELECT * FROM public.bond_payment_read($1,NULL,$2,FALSE);
    END IF;
END
$payments$;

CREATE FUNCTION public.bond_payment_candidates(
    after_due_on DATE, after_issue_id BIGINT, after_portfolio_id BIGINT, page_size INTEGER
) RETURNS TABLE (due_on DATE, issue_id BIGINT, portfolio_id BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $payments$
    WITH due_groups AS (
        SELECT min(e.due_on) AS due_on, e.issue_id, e.portfolio_id
        FROM public.bond_payment_read(NULL,NULL,statement_timestamp(),TRUE) e
        WHERE e.status='pending'
        GROUP BY e.issue_id,e.portfolio_id
    )
    SELECT g.due_on,g.issue_id,g.portfolio_id FROM due_groups g
    WHERE ($1 IS NULL AND $2 IS NULL AND $3 IS NULL)
        OR (g.due_on,g.issue_id,g.portfolio_id) > ($1,$2,$3)
    ORDER BY g.due_on,g.issue_id,g.portfolio_id
    LIMIT least(100,greatest(0,coalesce($4,0)))
$payments$;

CREATE FUNCTION public.apply_bond_payments(target_issue_id BIGINT, target_portfolio_id BIGINT)
RETURNS TABLE (
    disposition TEXT, receipt_id BIGINT, obligation_id BIGINT, issue_id BIGINT,
    portfolio_id BIGINT, kind TEXT, effective_on DATE, recorded_at TIMESTAMPTZ, amount NUMERIC
)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $payments$
DECLARE
    issue_row public.bond_issues%ROWTYPE;
    account public.accounts%ROWTYPE;
    position public.holdings%ROWTYPE;
    applied_at TIMESTAMPTZ;
    recorded_ids BIGINT[] := '{}';
    receipt BIGINT;
    effect RECORD;
    credit NUMERIC;
    inconsistent BOOLEAN;
    running_cash NUMERIC;
    face NUMERIC;
    basis NUMERIC;
    remaining_face NUMERIC;
    remaining_basis NUMERIC;
    outcome TEXT := 'no_effect';
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'bond payment requires read committed' USING ERRCODE='22023';
    END IF;
    SELECT b.* INTO issue_row FROM public.bond_issues b WHERE b.id=$1;
    IF issue_row.id IS NOT NULL THEN
        -- Same namespace and signed SHA-256 prefix as lock_bond_issue.
        PERFORM pg_advisory_xact_lock(
            1112493636, ('x' || left(encode(sha256(convert_to(issue_row.issue_key,'UTF8')),'hex'),8))::bit(32)::int
        );
        SELECT a.* INTO account FROM public.accounts a WHERE a.id=$2 FOR UPDATE;
        SELECT h.* INTO position FROM public.holdings h
        WHERE h.portfolio_id=account.id AND h.coin_id=issue_row.coin_id AND h.user_id=account.user_id
        FOR UPDATE;
        applied_at := clock_timestamp();
    END IF;

    IF account.id IS NOT NULL AND account.closed_at IS NULL THEN
        SELECT coalesce(sum(e.amount) FILTER (WHERE e.status='pending'),0),
            coalesce(bool_or(e.status='inconsistent'),FALSE)
        INTO credit,inconsistent
        FROM public.bond_payment_read(ARRAY[account.id],issue_row.id,applied_at,TRUE) e;

        IF inconsistent OR account.cash + credit >= 1e12 THEN
            outcome := 'refused';
        ELSIF credit > 0 THEN
            running_cash := account.cash;
            face := coalesce(position.quantity,0);
            basis := coalesce(position.cost_basis,0);
            FOR effect IN
                SELECT e.* FROM public.bond_payment_read(ARRAY[account.id],issue_row.id,applied_at,TRUE) e
                WHERE e.status='pending'
                ORDER BY e.due_on, e.kind, e.nominal_on, e.obligation_id
            LOOP
                remaining_face := face;
                remaining_basis := basis;
                IF effect.kind = 'principal' THEN
                    remaining_face := 0;
                    remaining_basis := 0;
                    UPDATE public.holdings h SET quantity=0,cost_basis=0 WHERE h.id=position.id;
                END IF;

                INSERT INTO public.bond_payment_receipts (
                    obligation_id,issue_id,review_id,portfolio_id,user_id,kind,effective_on,recorded_at,
                    cutoff_fill_id,credited_face,amount,cash_before,cash_after,face_before,face_after,
                    basis_before,basis_after
                ) VALUES (
                    effect.obligation_id,issue_row.id,effect.review_id,account.id,account.user_id,
                    effect.kind,effect.due_on,applied_at,effect.cutoff_fill_id,effect.credited_face,
                    effect.amount,running_cash,running_cash+effect.amount,face,remaining_face,basis,remaining_basis
                ) RETURNING id INTO receipt;
                recorded_ids := array_append(recorded_ids,receipt);
                running_cash := running_cash + effect.amount;
                face := remaining_face;
                basis := remaining_basis;
            END LOOP;
            UPDATE public.accounts a SET cash=running_cash WHERE a.id=account.id;
        END IF;
    END IF;

    -- Earlier immutable facts remain replayable even if the contract or portfolio is now held.
    RETURN QUERY
        SELECT CASE WHEN r.id=ANY(recorded_ids) THEN 'posted' ELSE 'replayed' END,
            r.id,r.obligation_id,r.issue_id,r.portfolio_id,r.kind,r.effective_on,r.recorded_at,r.amount
        FROM public.bond_payment_receipts r
        WHERE r.issue_id=issue_row.id AND r.portfolio_id=account.id AND r.user_id=account.user_id
        ORDER BY r.effective_on,r.id;
    IF NOT FOUND OR outcome='refused' THEN
        RETURN QUERY SELECT outcome,NULL::BIGINT,NULL::BIGINT,$1,$2,NULL::TEXT,
            NULL::DATE,NULL::TIMESTAMPTZ,NULL::NUMERIC;
    END IF;
END
$payments$;

REVOKE ALL ON FUNCTION public.bond_payment_read(BIGINT[],BIGINT,TIMESTAMPTZ,BOOLEAN),
    public.bond_payment_entitlements(BIGINT[],TIMESTAMPTZ),
    public.bond_payment_candidates(DATE,BIGINT,BIGINT,INTEGER),
    public.apply_bond_payments(BIGINT,BIGINT)
FROM PUBLIC,birja_app,birja_scheduler;


-- Preserve the predecessor's stock split grants while guarding bond face.
CREATE FUNCTION public.check_bond_scheduler_quantity() RETURNS trigger
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog,public,pg_temp AS $payments$
BEGIN
    IF EXISTS (SELECT FROM public.coins c WHERE c.id=OLD.coin_id AND c.asset_class='bond') THEN
        RAISE EXCEPTION 'bond quantity requires settlement authority' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END
$payments$;

CREATE TRIGGER bond_scheduler_quantity_authority
 BEFORE UPDATE OF quantity ON public.holdings FOR EACH ROW
 WHEN (current_user = 'birja_scheduler')
 EXECUTE FUNCTION public.check_bond_scheduler_quantity();
REVOKE ALL ON FUNCTION public.check_bond_scheduler_quantity()
FROM PUBLIC,birja_app,birja_scheduler;
