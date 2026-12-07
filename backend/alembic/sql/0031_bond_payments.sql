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
       length(btrim(source_id)) BETWEEN 1 AND 128 AND length(btrim(source_version)) BETWEEN 1 AND 128
       AND length(btrim(review_scope)) BETWEEN 1 AND 128),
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
       AND isfinite(cutoff_at) AND isfinite(payable_at) AND cutoff_at <= payable_at),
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
