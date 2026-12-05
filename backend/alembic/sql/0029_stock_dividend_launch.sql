CREATE TABLE public.stock_dividend_launch_policy (
 singleton boolean PRIMARY KEY,
 launch_date date NOT NULL,
 bound_at timestamptz NOT NULL,
 CONSTRAINT ck_stock_dividend_launch_policy_singleton CHECK (singleton),
 CONSTRAINT ck_stock_dividend_launch_policy_ny_date CHECK (
   isfinite(bound_at) AND launch_date=(bound_at AT TIME ZONE 'America/New_York')::date)
);

CREATE FUNCTION public.bind_stock_dividend_launch(p_launch_date date) RETURNS date
LANGUAGE plpgsql SECURITY INVOKER
SET search_path=pg_catalog,pg_temp AS $bind$
DECLARE saved date; bound timestamptz;
BEGIN
 IF session_user<>'birja_migrator' OR current_user<>session_user THEN
  RAISE EXCEPTION 'dividend launch requires authenticated migrator' USING ERRCODE='42501';
 END IF;
 LOCK TABLE public.stock_dividend_launch_policy IN SHARE ROW EXCLUSIVE MODE;
 SELECT launch_date INTO saved FROM public.stock_dividend_launch_policy;
 IF FOUND THEN
  IF p_launch_date IS DISTINCT FROM saved THEN
   RAISE EXCEPTION 'dividend launch date already bound' USING ERRCODE='22023';
  END IF;
  RETURN saved;
 END IF;
 bound:=clock_timestamp();
 IF p_launch_date IS DISTINCT FROM (bound AT TIME ZONE 'America/New_York')::date THEN
  RAISE EXCEPTION 'dividend launch date must be current in New York' USING ERRCODE='22023';
 END IF;
 INSERT INTO public.stock_dividend_launch_policy(singleton,launch_date,bound_at)
 VALUES(true,p_launch_date,bound);
 RETURN p_launch_date;
END $bind$;

CREATE TRIGGER stock_dividend_launch_policy_immutable
BEFORE UPDATE OR DELETE ON public.stock_dividend_launch_policy
FOR EACH ROW EXECUTE FUNCTION public.reject_stock_dividend_mutation();

REVOKE ALL ON public.stock_dividend_launch_policy
 FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;
REVOKE ALL ON FUNCTION public.bind_stock_dividend_launch(date)
 FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;

CREATE OR REPLACE FUNCTION public.apply_stock_dividend(
 p_event bigint,p_entitlement bigint,p_revision text,p_fingerprint text)
RETURNS TABLE(payment_id bigint,decision_id bigint,outcome text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $apply$
DECLARE cid bigint; uid bigint; pid bigint; cash numeric; authority jsonb; final_authority jsonb;
 en public.stock_dividend_entitlements%ROWTYPE; rv public.stock_action_revisions%ROWTYPE;
 original public.stock_dividend_payments%ROWTYPE; prior public.stock_dividend_decisions%ROWTYPE;
 last_application bigint; desired numeric; raw numeric; cents numeric; delta numeric;
 cumulative numeric; applied numeric; result_outcome text; result_reason text; did bigint;
 terms jsonb; saved_symbol text; saved_name text; recorded timestamptz;
BEGIN
 IF NOT EXISTS (SELECT FROM public.stock_dividend_launch_policy) THEN
   RAISE EXCEPTION 'dividend launch policy is not bound' USING ERRCODE='22023'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'dividend requires read committed' USING ERRCODE='22023'; END IF;
 SELECT ev.coin_id,en0.user_id,en0.portfolio_id INTO cid,uid,pid FROM public.stock_action_events ev
 JOIN public.stock_dividend_entitlements en0 ON en0.event_id=ev.id
 WHERE ev.id=p_event AND en0.id=p_entitlement;
 IF NOT FOUND THEN RAISE EXCEPTION 'dividend work missing' USING ERRCODE='22023'; END IF;
 IF EXISTS(SELECT FROM public.stock_catalog_instruments WHERE coin_id=cid) THEN
   PERFORM pg_advisory_xact_lock_shared(1026019025::bigint);
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('birja.stock.instrument:'||cid::text,0));
 SELECT ac.cash INTO cash FROM public.accounts ac
 WHERE ac.id=pid AND ac.user_id=uid AND ac.closed_at IS NULL FOR UPDATE;
 IF NOT FOUND THEN
   RAISE EXCEPTION 'dividend portfolio unavailable' USING ERRCODE='22023'; END IF;
 SELECT * INTO original FROM public.stock_dividend_payments p
 WHERE p.event_id=p_event AND p.portfolio_id=pid AND p.user_id=uid;
 IF original.id IS NOT NULL AND original.revision_fingerprint=p_revision
   AND original.entitlement_id=p_entitlement AND original.entitlement_fingerprint=p_fingerprint THEN
   RETURN QUERY SELECT original.id,NULL::bigint,'original'::text; RETURN;
 END IF;
 IF original.id IS NOT NULL THEN
   SELECT * INTO prior FROM public.stock_dividend_decisions d
    WHERE d.payment_id=original.id AND d.portfolio_id=pid AND d.user_id=uid AND d.revision_fingerprint=p_revision
    AND d.entitlement_id=p_entitlement AND d.entitlement_fingerprint=p_fingerprint
    AND d.outcome IN ('applied','verified_no_change') ORDER BY d.id DESC LIMIT 1;
   IF FOUND THEN RETURN QUERY SELECT original.id,prior.id,prior.outcome; RETURN; END IF;
 END IF;
authority:=public.stock_dividend_authority(p_event,p_entitlement,p_revision,p_fingerprint,true,NULL);
 en:=jsonb_populate_record(NULL::public.stock_dividend_entitlements,authority->'entitlement');
 rv:=jsonb_populate_record(NULL::public.stock_action_revisions,authority->'revision');
 terms:=rv.normalized_terms;
 raw:=en.eligible_quantity*(terms->>'rate')::numeric;
 IF NOT(raw>=0 AND raw<1e12) THEN
   RAISE EXCEPTION 'dividend numeric range' USING ERRCODE='22003'; END IF;
 cents:=trunc(raw*100);
 desired:=(cents+CASE WHEN raw*100-cents>0.5 OR
   (raw*100-cents=0.5 AND mod(cents,2)=1) THEN 1 ELSE 0 END)/100;
 IF NOT(desired>=0 AND desired<1e12 AND cash>=0 AND cash<1e12 AND cash=trunc(cash,2)) THEN
   RAISE EXCEPTION 'dividend numeric range' USING ERRCODE='22003'; END IF;
 recorded:=clock_timestamp();
 IF authority ? 'catalog' THEN
   saved_symbol:=authority->'catalog'->'label'->>'symbol';
   saved_name:=authority->'catalog'->'label'->>'name';
   IF original.id IS NOT NULL AND (original.symbol,original.company_name)
       IS DISTINCT FROM (saved_symbol,saved_name) THEN
     RAISE EXCEPTION 'catalog dividend original label changed' USING ERRCODE='22023';
   END IF;
 ELSE
   saved_symbol:=authority->'coin'->>'symbol'; saved_name:=authority->'coin'->>'name';
 END IF;
 IF original.id IS NULL THEN
   IF cash+desired>=1e12 THEN RAISE EXCEPTION 'dividend cash overflow' USING ERRCODE='22003';
END IF;
   INSERT INTO public.stock_dividend_payments(event_id,coin_id,portfolio_id,user_id,revision_id,
    revision_fingerprint,entitlement_id,entitlement_fingerprint,symbol,company_name,
    cutoff,cutoff_rule,units_basis,unit_epoch,eligible_quantity,rate,ex_date,record_date,
    payable_date,original_amount,recorded_at,cash_after)
   VALUES(p_event,cid,pid,uid,rv.id,rv.fingerprint,en.id,en.fingerprint,saved_symbol,saved_name,
en.cutoff,en.cutoff_rule,en.units_basis,en.unit_epoch,en.eligible_quantity,(terms->>'rate')::numeric,
    (terms->>'ex_date')::date,(terms->>'record_date')::date,(terms->>'payable_date')::date,
    desired,recorded,cash+desired) RETURNING * INTO original;
   UPDATE public.accounts SET cash=accounts.cash+desired WHERE id=pid AND user_id=uid AND closed_at IS NULL;
   result_outcome:='original'; did:=NULL;
 ELSE
   SELECT original.original_amount+coalesce(sum(d.applied_delta),0) INTO cumulative
     FROM public.stock_dividend_decisions d WHERE d.payment_id=original.id AND d.portfolio_id=pid AND d.user_id=uid;
   delta:=desired-cumulative;
   IF NOT(cumulative>=0 AND cumulative<1e12 AND cash+delta<1e12) THEN
     RAISE EXCEPTION 'dividend numeric range' USING ERRCODE='22003'; END IF;
   result_outcome:=CASE WHEN delta=0 THEN 'verified_no_change'
     WHEN cash+delta<0 THEN 'held_unaffordable' ELSE 'applied' END;
   result_reason:=CASE result_outcome WHEN 'applied' THEN 'target_applied'
     WHEN 'held_unaffordable' THEN 'insufficient_cash' ELSE 'target_unchanged' END;
   applied:=CASE WHEN result_outcome='applied' THEN delta ELSE 0 END;
   SELECT * INTO prior FROM public.stock_dividend_decisions d
     WHERE d.payment_id=original.id AND d.portfolio_id=pid AND d.user_id=uid ORDER BY d.id DESC LIMIT 1;
   SELECT d.id INTO last_application FROM public.stock_dividend_decisions d
     WHERE d.payment_id=original.id AND d.portfolio_id=pid AND d.user_id=uid AND d.outcome IN ('applied','verified_no_change')
     ORDER BY d.id DESC LIMIT 1;
   INSERT INTO public.stock_dividend_decisions(payment_id,portfolio_id,user_id,event_id,coin_id,
    revision_id,revision_fingerprint,entitlement_id,entitlement_fingerprint,
    previous_decision_id,previous_application_id,desired_total,cumulative_applied_before,
    proposed_delta,applied_delta,outcome,reason,status_identity,recorded_at,cash_after,
    symbol,company_name,cutoff,cutoff_rule,units_basis,unit_epoch,eligible_quantity,rate,
    ex_date,record_date,payable_date)
   VALUES(original.id,pid,uid,p_event,cid,rv.id,rv.fingerprint,en.id,en.fingerprint,
    prior.id,last_application,desired,cumulative,delta,applied,result_outcome,result_reason,
    'epoch:'||(authority->'action'->>'epoch')||':'||result_reason,
    recorded,cash+applied,saved_symbol,saved_name,en.cutoff,en.cutoff_rule,en.units_basis,
    en.unit_epoch,en.eligible_quantity,(terms->>'rate')::numeric,(terms->>'ex_date')::date,
    (terms->>'record_date')::date,(terms->>'payable_date')::date)
   ON CONFLICT DO NOTHING RETURNING id INTO did;
   IF did IS NULL THEN
     SELECT d.id INTO STRICT did FROM public.stock_dividend_decisions d
      WHERE d.payment_id=original.id AND d.portfolio_id=pid AND d.user_id=uid AND d.revision_fingerprint=rv.fingerprint
      AND d.entitlement_id=en.id AND d.status_identity=
        'epoch:'||(authority->'action'->>'epoch')||':'||result_reason
      AND d.outcome=result_outcome ORDER BY d.id DESC LIMIT 1;
   ELSIF applied<>0 THEN
     UPDATE public.accounts SET cash=accounts.cash+applied WHERE id=pid AND user_id=uid AND closed_at IS NULL;
   END IF;
 END IF;
 SET CONSTRAINTS ALL IMMEDIATE;
 final_authority:=public.stock_dividend_authority(
   p_event,p_entitlement,p_revision,p_fingerprint,true,authority);
 RETURN QUERY SELECT original.id,did,result_outcome;
END $apply$;

CREATE OR REPLACE FUNCTION public.record_stock_dividend_hold(p_payment bigint,p_revision text)
RETURNS TABLE(payment_id bigint,decision_id bigint,outcome text)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog,public,pg_temp AS $hold$
DECLARE original public.stock_dividend_payments%ROWTYPE;
 en public.stock_dividend_entitlements%ROWTYPE; rv public.stock_action_revisions%ROWTYPE;
 authority jsonb; final_authority jsonb; cash numeric; cumulative numeric;
 prior bigint; application bigint; did bigint; status text;
BEGIN
 IF NOT EXISTS (SELECT FROM public.stock_dividend_launch_policy) THEN
   RAISE EXCEPTION 'dividend launch policy is not bound' USING ERRCODE='22023'; END IF;
 IF current_setting('transaction_isolation')<>'read committed' THEN
   RAISE EXCEPTION 'dividend requires read committed' USING ERRCODE='22023'; END IF;
 SELECT * INTO STRICT original FROM public.stock_dividend_payments p WHERE p.id=p_payment;
 IF EXISTS(SELECT FROM public.stock_catalog_instruments WHERE coin_id=original.coin_id) THEN
   PERFORM pg_advisory_xact_lock_shared(1026019025::bigint);
 END IF;
 PERFORM pg_advisory_xact_lock(hashtextextended('birja.stock.instrument:'||original.coin_id::text,0));
 SELECT ac.cash INTO cash FROM public.accounts ac
 WHERE ac.id=original.portfolio_id AND ac.user_id=original.user_id
 AND ac.closed_at IS NULL FOR UPDATE;
 IF NOT FOUND THEN
   RAISE EXCEPTION 'dividend portfolio unavailable' USING ERRCODE='22023'; END IF;
 SELECT * INTO en FROM public.stock_dividend_entitlements e
   WHERE e.event_id=original.event_id AND e.portfolio_id=original.portfolio_id
   AND e.user_id=original.user_id
   ORDER BY e.version DESC,e.id DESC LIMIT 1;
 authority:=public.stock_dividend_authority(original.event_id,en.id,p_revision,NULL,false,NULL);
 IF authority ? 'catalog' AND (original.symbol,original.company_name) IS DISTINCT FROM
     (authority->'catalog'->'label'->>'symbol',authority->'catalog'->'label'->>'name') THEN
   RAISE EXCEPTION 'catalog dividend original label changed' USING ERRCODE='22023';
 END IF;
 rv:=jsonb_populate_record(NULL::public.stock_action_revisions,authority->'revision');
 status:='epoch:'||(authority->'action'->>'epoch')||chr(58)||'terms_unverified';
 SELECT d.id INTO did FROM public.stock_dividend_decisions d WHERE d.payment_id=original.id AND d.portfolio_id=original.portfolio_id
   AND d.user_id=original.user_id
   AND d.revision_fingerprint=p_revision AND d.entitlement_id IS NOT DISTINCT FROM
     CASE WHEN en.revision_id=rv.id THEN en.id ELSE NULL END
   AND d.status_identity=status AND d.outcome='held_uncertain';
 IF did IS NULL THEN
   SELECT original.original_amount+coalesce(sum(d.applied_delta),0) INTO cumulative
     FROM public.stock_dividend_decisions d WHERE d.payment_id=original.id AND d.portfolio_id=original.portfolio_id
   AND d.user_id=original.user_id;
   SELECT d.id INTO prior FROM public.stock_dividend_decisions d
     WHERE d.payment_id=original.id AND d.portfolio_id=original.portfolio_id
   AND d.user_id=original.user_id ORDER BY d.id DESC LIMIT 1;
   SELECT d.id INTO application FROM public.stock_dividend_decisions d
     WHERE d.payment_id=original.id AND d.portfolio_id=original.portfolio_id
   AND d.user_id=original.user_id AND d.outcome IN ('applied','verified_no_change')
     ORDER BY d.id DESC LIMIT 1;
   INSERT INTO public.stock_dividend_decisions(payment_id,portfolio_id,user_id,event_id,coin_id,
    revision_id,revision_fingerprint,entitlement_id,entitlement_fingerprint,
    previous_decision_id,previous_application_id,cumulative_applied_before,
    applied_delta,outcome,reason,status_identity,recorded_at,cash_after,symbol,company_name)
   VALUES(original.id,original.portfolio_id,original.user_id,original.event_id,original.coin_id,rv.id,rv.fingerprint,
    CASE WHEN en.revision_id=rv.id THEN en.id ELSE NULL END,
    CASE WHEN en.revision_id=rv.id THEN en.fingerprint ELSE NULL END,
    prior,application,cumulative,0,'held_uncertain','terms_unverified',status,
    clock_timestamp(),cash,original.symbol,original.company_name) RETURNING id INTO did;
 END IF;
 SET CONSTRAINTS ALL IMMEDIATE;
final_authority:=public.stock_dividend_authority(original.event_id,en.id,p_revision,NULL,false,authority);
 RETURN QUERY SELECT original.id,did,'held_uncertain'::text;
END $hold$;
