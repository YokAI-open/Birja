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

CREATE FUNCTION public.stock_catalog_action_context(
 p_coin bigint,p_event bigint,p_revision bigint,p_at timestamptz,p_cutoff timestamptz,
 p_verified boolean,p_dividend_rollover boolean
) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog,public,pg_temp AS $catalog_action$
DECLARE
 binding public.stock_catalog_instruments%ROWTYPE;
 listing public.stock_catalog_listings%ROWTYPE;
 original_listing public.stock_catalog_listings%ROWTYPE;
 revision_listing public.stock_catalog_listings%ROWTYPE;
 coverage public.stock_catalog_action_coverage%ROWTYPE;
 admission record;
 original_admission record;
 action_state public.stock_action_state%ROWTYPE;
 original public.stock_action_revisions%ROWTYPE;
 target public.stock_action_revisions%ROWTYPE;
 action_fields constant jsonb := '{
   "provider_event_id":["collection","derivation","storage","backup"],
   "symbol":["collection","derivation","storage","backup"],
   "event_type":["collection","derivation","storage","backup"],
   "process_date":["collection","derivation","storage","backup"],
   "terms":["collection","derivation","storage","backup"]
 }'::jsonb;
BEGIN
 SELECT * INTO binding FROM public.stock_catalog_instruments WHERE coin_id=p_coin;
 IF NOT FOUND THEN RETURN NULL; END IF;
 SELECT * INTO listing FROM public.stock_catalog_listings WHERE id=binding.listing_id;
 SELECT * INTO coverage FROM public.stock_catalog_action_coverage WHERE coin_id=p_coin;
 SELECT * INTO action_state FROM public.stock_action_state WHERE coin_id=p_coin;
 SELECT id,artifact,reviewed_at,valid_until,revoked_at,fields,scope,is_fixture INTO admission
   FROM public.stock_catalog_admissions WHERE id=coverage.admission_id;
 SELECT rv.* INTO target FROM public.stock_action_revisions rv
   JOIN public.stock_action_events ev ON ev.id=rv.event_id AND ev.current_revision_id=rv.id
   JOIN public.stock_action_sources src ON src.id=rv.source_id AND src.event_id=ev.id
   WHERE ev.id=p_event AND ev.coin_id=p_coin AND rv.id=p_revision
     AND src.provider='alpaca' AND src.product='actions';
 SELECT rv.* INTO original FROM public.stock_action_revisions rv
   WHERE rv.event_id=p_event AND rv.ordinal=1;
 SELECT id,artifact,reviewed_at,valid_until,revoked_at,fields,scope,is_fixture
   INTO original_admission FROM public.stock_catalog_admissions
   WHERE id=original.admission_generation;
 SELECT * INTO original_listing FROM public.stock_catalog_listings
   WHERE security_id=binding.catalog_id
     AND to_jsonb(id::text)=original.normalized_terms->'listing_id';
 SELECT * INTO revision_listing FROM public.stock_catalog_listings
   WHERE security_id=binding.catalog_id
     AND to_jsonb(id::text)=target.normalized_terms->'listing_id';
 IF NOT coalesce(
   coverage.listing_id=binding.listing_id
   AND binding.promoted_at<=coverage.journal_origin
   AND coverage.journal_origin=action_state.journal_start_at
   AND coverage.observed_at<=p_at
   AND action_state.admission_generation=admission.id
   AND (target.admission_generation=admission.id OR (p_verified AND p_dividend_rollover))
   AND target.observed_at<=p_at
   AND public.stock_catalog_scope_current(admission.id,'catalog_actions',binding,listing,
                                          p_at,action_fields)
   AND target.normalized_terms->'catalog_id'=to_jsonb(binding.catalog_id::text)
   AND original.normalized_terms->'catalog_id'=to_jsonb(binding.catalog_id::text)
   AND target.normalized_terms->>'coin_id'=p_coin::text
   AND original.normalized_terms->>'coin_id'=p_coin::text
   AND target.normalized_terms->>'provider_asset_id'=revision_listing.provider_asset_id
   AND revision_listing.provider_asset_id=listing.provider_asset_id
   AND original.normalized_terms->>'provider_asset_id'=original_listing.provider_asset_id
   AND original_listing.provider_asset_id=listing.provider_asset_id
   AND original.normalized_terms->>'symbol'=original_listing.ticker
   AND original_listing.evidence_at<=original.observed_at
   AND original.observed_at<original_listing.valid_until
   AND original_admission.artifact='catalog_actions'
   AND original_admission.is_fixture=admission.is_fixture
   AND original_admission.reviewed_at<=original.observed_at
   AND (original_admission.revoked_at IS NULL
        OR original.observed_at<original_admission.revoked_at)
   AND original.observed_at<original_admission.valid_until
   AND original_admission.fields @> action_fields
   AND original_admission.scope @> jsonb_build_object(
     'catalog_id',binding.catalog_id::text,'listing_id',original_listing.id::text,
     'provider_asset_id',original_listing.provider_asset_id,
     'account',admission.scope->'account','server',admission.scope->'server',
     'feed','alpaca-corporate-actions')
   AND (original_listing.ticker=listing.ticker OR EXISTS(
     SELECT FROM public.stock_catalog_aliases a
       WHERE a.listing_id=listing.id AND a.security_id=binding.catalog_id
         AND a.namespace='former' AND a.symbol=original_listing.ticker
         AND a.verified_at<=p_at AND p_at<a.valid_until))
   AND (target.normalized_terms->>'symbol'=revision_listing.ticker
     OR EXISTS(SELECT FROM public.stock_catalog_aliases a
       WHERE a.listing_id=revision_listing.id AND a.security_id=binding.catalog_id
         AND a.namespace='former' AND a.symbol=target.normalized_terms->>'symbol'
         AND a.verified_at<=target.observed_at AND target.observed_at<a.valid_until))
   AND (revision_listing.id=listing.id OR EXISTS(
     SELECT FROM public.stock_catalog_aliases a
       WHERE a.listing_id=listing.id AND a.security_id=binding.catalog_id
         AND a.namespace='former' AND a.symbol=revision_listing.ticker
         AND a.verified_at<=p_at AND p_at<a.valid_until
     ) OR revision_listing.ticker=listing.ticker),false)
 THEN RAISE EXCEPTION 'catalog action identity unavailable' USING ERRCODE='22023'; END IF;
 IF p_verified AND NOT coalesce(
   p_cutoff IS NOT NULL AND coverage.journal_origin<=p_cutoff
   AND coverage.coverage_start<=coverage.journal_origin
   AND p_cutoff<=coverage.covered_until AND coverage.covered_until<=p_at
   AND coverage.coverage_start=action_state.coverage_start
   AND coverage.covered_until=action_state.covered_until
   AND coverage.cursor IS NOT DISTINCT FROM action_state.cursor
   AND coverage.valid_until=action_state.valid_until
   AND p_at<coverage.valid_until AND coverage.valid_until<=admission.valid_until
   AND action_state.health='current' AND action_state.checked_at=coverage.observed_at
   AND action_state.complete_from<=p_cutoff,false)
 THEN RAISE EXCEPTION 'catalog action coverage unavailable' USING ERRCODE='22023'; END IF;
 RETURN jsonb_build_object(
   'binding',to_jsonb(binding),'coverage',to_jsonb(coverage),'admission',to_jsonb(admission),
   'label',jsonb_build_object('symbol',original_listing.ticker,'name',original_listing.company_name),
   'provider_asset_id',listing.provider_asset_id)||CASE WHEN p_dividend_rollover
    THEN jsonb_build_object('listing',to_jsonb(listing)) ELSE '{}'::jsonb END;
END $catalog_action$;

REVOKE ALL ON FUNCTION public.stock_catalog_action_context(
 bigint,bigint,bigint,timestamptz,timestamptz,boolean,boolean)
 FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;

CREATE OR REPLACE FUNCTION public.stock_catalog_action_context(
 p_coin bigint,p_event bigint,p_revision bigint,p_at timestamptz,p_cutoff timestamptz,
 p_verified boolean
) RETURNS jsonb LANGUAGE sql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog,public,pg_temp AS $catalog_action$
 SELECT public.stock_catalog_action_context(p_coin,p_event,p_revision,p_at,p_cutoff,p_verified,false)
$catalog_action$;

-- Bind financial work to the completed check of one immutable economic revision.
CREATE FUNCTION public.stock_dividend_observation(
 p_revision public.stock_action_revisions,p_state public.stock_action_state,
 p_instrument public.stock_instruments,p_calendar bigint,p_grant jsonb,p_catalog jsonb,p_at timestamptz
) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog,pg_temp AS $observation$
DECLARE stage jsonb:=p_state.staged_continuation;
 marker jsonb:=stage->'last_completed'; replay jsonb:=marker->'replay';
 terms jsonb:=p_revision.normalized_terms; reviews jsonb:=p_grant->'scope'->'dividend_evidence';
 review jsonb; source public.stock_action_sources%ROWTYPE;
 observation public.stock_action_observations%ROWTYPE;
 direct boolean; expected_asset text; expected_symbol text;
BEGIN
 IF NOT coalesce(jsonb_typeof(marker)='object' AND jsonb_typeof(replay)='object'
   AND stage->'state_epoch'=to_jsonb(p_state.epoch)
   AND marker->'calendar_generation'=to_jsonb(p_calendar)
   AND marker->>'known_sweep_key' ~ '^[0-9a-f]{64}$'
   AND marker->>'policy_key' ~ '^[0-9a-f]{64}$'
   AND stage->'policy_key'=marker->'policy_key'
   AND (p_catalog IS NULL OR stage->>'completed_policy' ~ '^[0-9a-f]{64}$')
   AND jsonb_typeof(marker->'segment_days')='number'
   AND marker->>'segment_days' ~ '^[0-9]{1,3}$'
   AND (marker->>'segment_days')::integer BETWEEN 1 AND 366
   AND (marker->>'start')::timestamptz=p_state.coverage_start
   AND (marker->>'end')::timestamptz=p_state.covered_until
   AND (marker->>'checked_at')::timestamptz=p_state.checked_at
   AND p_state.coverage_start<=p_state.covered_until
   AND p_state.covered_until<=p_state.checked_at AND p_state.checked_at<=p_at
   AND (p_grant->>'reviewed_at')::timestamptz<=p_state.checked_at
   AND p_state.checked_at<p_state.valid_until AND p_at<p_state.valid_until
   AND replay->>'reason'='historical_until_close'
   AND replay->'target'=marker->'end' AND replay->'end'=marker->'end'
   AND isfinite((replay->>'start')::timestamptz)
   AND (p_catalog IS NOT NULL OR p_state.coverage_start<=(replay->>'start')::timestamptz)
   AND (replay->>'start')::timestamptz<=(replay->>'terminal_start')::timestamptz
   AND (replay->>'terminal_start')::timestamptz<=p_state.covered_until,false) THEN
  RAISE EXCEPTION 'dividend completion is unavailable' USING ERRCODE='22023';
 END IF;

 SELECT * INTO source FROM public.stock_action_sources s
  WHERE s.id=p_revision.source_id AND s.event_id=p_revision.event_id
  AND s.provider='alpaca' AND s.product='actions';
 IF NOT FOUND OR NOT coalesce(jsonb_typeof(reviews)='array'
   AND jsonb_array_length(reviews)<=128,false) THEN
  RAISE EXCEPTION 'dividend review is unavailable' USING ERRCODE='22023';
 END IF;
 expected_asset:=coalesce(p_catalog->>'provider_asset_id',p_instrument.provider_asset_id);
 expected_symbol:=coalesce(p_catalog->'listing'->>'ticker',terms->>'symbol');
 IF (SELECT count(*) FROM jsonb_array_elements(reviews) item
      WHERE item->>'provider_event_id'=source.provider_event_id)<>1 THEN
  RAISE EXCEPTION 'dividend review is unavailable' USING ERRCODE='22023';
 END IF;
 SELECT item INTO review FROM jsonb_array_elements(reviews) item
  WHERE item->>'provider_event_id'=source.provider_event_id;
 IF NOT coalesce(length(expected_asset) BETWEEN 1 AND 128
   AND expected_asset=terms->>'provider_asset_id'
   AND (p_catalog IS NOT NULL OR p_instrument.provider_verified_at<=p_at)
   AND p_grant->'scope'->'rest_symbols' @> to_jsonb(ARRAY[expected_symbol])
   AND review->>'provider_asset_id'=expected_asset AND review->>'symbol'=expected_symbol
   AND review->>'exchange'=CASE p_instrument.listing_exchange
      WHEN 'NASDAQ' THEN 'XNAS' WHEN 'NYSE' THEN 'XNYS' END
   AND (review->>'catalog_id') IS NOT DISTINCT FROM (terms->>'catalog_id')
   AND (review->>'listing_id') IS NOT DISTINCT FROM (terms->>'listing_id')
   AND review->'process_date'=terms->'process_date'
   AND review->'ex_date'=terms->'ex_date' AND review->'record_date'=terms->'record_date'
   AND review->'payable_date'=terms->'payable_date'
   AND review->>'rate' ~ '^[0-9]{1,12}([.][0-9]{1,8})?$'
   AND (review->>'rate')::numeric>0 AND (review->>'rate')::numeric=(terms->>'rate')::numeric
   AND review @> '{"currency":"USD","subtype":"ordinary","foreign":false,
                    "special":false,"due_bills":false}'::jsonb
   AND review->>'source' IN ('issuer_exchange','provider_semantics')
   AND review->>'evidence_ref' ~ '^[A-Za-z0-9_.:-]{1,128}$'
   AND review->>'evidence_digest' ~ '^[0-9a-f]{64}$'
   AND isfinite((review->>'reviewed_at')::timestamptz)
   AND isfinite((review->>'valid_until')::timestamptz)
   AND (review->>'reviewed_at')::timestamptz<=(p_grant->>'reviewed_at')::timestamptz
   AND p_at<(review->>'valid_until')::timestamptz,false) THEN
  RAISE EXCEPTION 'dividend review is unavailable' USING ERRCODE='22023';
 END IF;

 direct:=coalesce(p_revision.admission_generation=p_state.admission_generation
   AND review->'evidence_ref'=terms->'dividend_evidence_ref'
   AND review->'evidence_digest'=terms->'dividend_evidence_digest'
   AND p_at<(terms->>'dividend_evidence_valid_until')::timestamptz
   AND (terms->>'dividend_evidence_valid_until')::timestamptz<=(review->>'valid_until')::timestamptz,false);
 SELECT * INTO observation FROM public.stock_action_observations o
  WHERE o.event_id=p_revision.event_id AND o.source_id=source.id AND o.revision_id=p_revision.id
  AND o.admission_generation=p_state.admission_generation AND o.observed_at<=p_state.checked_at
  AND o.observed_at>=(p_grant->>'reviewed_at')::timestamptz
  AND ((direct AND o.source_kind IN ('rest','replay'))
    OR (o.source_kind='rest' AND o.mutation_id IS NULL
      AND o.cycle_id=marker->>'known_sweep_key' AND o.observed_at>p_revision.observed_at))
  ORDER BY o.id DESC LIMIT 1;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'dividend observation is unavailable' USING ERRCODE='22023';
 END IF;
 RETURN jsonb_build_object('source',to_jsonb(source),'observation',to_jsonb(observation),
                           'review',review,'completion',marker);
END $observation$;

REVOKE ALL ON FUNCTION public.stock_dividend_observation(public.stock_action_revisions,
 public.stock_action_state,public.stock_instruments,bigint,jsonb,jsonb,timestamptz)
 FROM PUBLIC,birja_app,birja_scheduler,birja_action_operator;

CREATE OR REPLACE FUNCTION public.stock_dividend_authority(
 p_event bigint,p_entitlement bigint,p_revision text,p_fingerprint text,
 p_verified boolean,p_expected jsonb)
RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY INVOKER
SET search_path=pg_catalog,public,pg_temp AS $authority$
DECLARE r record; a jsonb; n timestamptz; result jsonb; terms jsonb; v jsonb;
 catalog jsonb; action_grant jsonb; calendar_grant jsonb; launch_date date; proof jsonb;
BEGIN
 SELECT ev AS event,rv AS revision,en AS entitlement,st AS action,
   ac.id AS portfolio_id,ac.user_id AS portfolio_owner,ac.closed_at AS portfolio_closed_at,
   i AS instrument,c AS coin,se AS cutoff_session,
   (SELECT coalesce(sum(m.quantity),0) FROM public.stock_ownership_movements m
    WHERE m.coin_id=ev.coin_id AND m.portfolio_id=en.portfolio_id AND m.user_id=en.user_id
    AND (m.economic_at<en.cutoff OR (m.economic_at=en.cutoff
      AND m.cause_kind='split' AND m.unit_epoch<=en.unit_epoch))) AS historical_quantity,
   (SELECT coalesce(max(m.sequence),0) FROM public.stock_ownership_movements m
    WHERE m.coin_id=ev.coin_id AND (m.economic_at<en.cutoff OR (m.economic_at=en.cutoff
      AND m.cause_kind='split' AND m.unit_epoch<=en.unit_epoch))) AS historical_sequence,
   (SELECT count(*) FROM public.stock_split_applications sp
    WHERE sp.coin_id=ev.coin_id AND sp.cutoff<en.cutoff) AS natural_units,
   EXISTS(SELECT FROM public.stock_split_applications sp WHERE sp.coin_id=ev.coin_id
     AND sp.cutoff=en.cutoff AND sp.new_unit_epoch=en.unit_epoch) AS boundary_units,
   EXISTS(SELECT FROM public.stock_action_events evs JOIN public.stock_action_revisions rvs
      ON rvs.id=evs.current_revision_id WHERE evs.coin_id=ev.coin_id
      AND rvs.classification='supported_forward_split' AND rvs.verified_cutoff<=en.cutoff
      AND NOT EXISTS(SELECT FROM public.stock_split_applications sp
        WHERE sp.economic_event_id=evs.id AND sp.revision_id=rvs.id)) AS unresolved_split,
   (SELECT jsonb_agg(to_jsonb(ad) ORDER BY ad.product)
    FROM public.stock_data_admissions ad
    WHERE ad.product IN ('actions','calendar','reference')) AS admissions,
   EXISTS(SELECT FROM public.stock_dividend_entitlements newer
     WHERE newer.event_id=ev.id AND newer.portfolio_id=en.portfolio_id
       AND newer.user_id=en.user_id
       AND (newer.version,newer.id)>(en.version,en.id)) AS newer,
   EXISTS(SELECT FROM public.stock_action_events he
    WHERE he.coin_id=ev.coin_id AND
     (EXISTS(SELECT FROM public.stock_action_revisions hr WHERE hr.event_id=he.id
       AND hr.classification NOT IN ('supported_dividend','supported_forward_split'))
      OR EXISTS(SELECT FROM public.stock_action_observations ob WHERE ob.event_id=he.id
        AND ob.source_kind='missing_or_uncertain'))
    AND NOT EXISTS(SELECT FROM public.stock_action_resolutions rs
      WHERE rs.event_id=he.id AND rs.coin_id=he.coin_id
      AND rs.expected_revision=he.current_revision_id
      AND rs.decision IN
('confirm_no_effect','accept_corrected_supported_revision','link_verified_alias')
      AND rs.evidence->'format'='1'::jsonb
      AND rs.evidence->'held_revision_ids'=(SELECT jsonb_agg(h.id ORDER BY h.id)
       FROM (SELECT id FROM public.stock_action_revisions WHERE event_id=he.id
         ORDER BY id LIMIT 129) h)
      AND NOT EXISTS(SELECT FROM public.stock_action_observations ob WHERE ob.event_id=he.id
       AND ob.source_kind='missing_or_uncertain' AND ob.id>CASE WHEN
        rs.evidence->>'observation_id' ~ '^[0-9]{1,16}$'
        THEN (rs.evidence->>'observation_id')::bigint ELSE 0 END))) AS held
 INTO r FROM public.stock_action_events ev
 JOIN public.stock_action_revisions rv ON rv.id=ev.current_revision_id AND rv.event_id=ev.id
 JOIN public.stock_instruments i ON i.coin_id=ev.coin_id
 JOIN public.coins c ON c.id=i.coin_id
 JOIN public.stock_action_state st ON st.coin_id=ev.coin_id
 LEFT JOIN public.stock_dividend_entitlements en ON en.id=p_entitlement
 LEFT JOIN public.accounts ac ON ac.id=en.portfolio_id AND ac.user_id=en.user_id
 LEFT JOIN public.stock_sessions se ON se.exchange=i.listing_exchange
   AND se.session_date=CASE WHEN p_verified THEN (rv.normalized_terms->>'ex_date')::date ELSE
NULL END
 WHERE ev.id=p_event;
 n:=clock_timestamp();
 IF NOT FOUND OR p_revision IS NULL OR (r.revision).fingerprint IS DISTINCT FROM p_revision
 THEN RAISE EXCEPTION 'dividend authority changed' USING ERRCODE='22023'; END IF;
 IF r.portfolio_id IS NULL OR r.portfolio_closed_at IS NOT NULL THEN
   RAISE EXCEPTION 'dividend portfolio unavailable' USING ERRCODE='22023'; END IF;
 catalog:=public.stock_catalog_action_context(
   (r.event).coin_id,p_event,(r.revision).id,n,(r.entitlement).cutoff,p_verified,p_verified);
 IF catalog IS NOT NULL THEN
   r.admissions:=(SELECT jsonb_agg(ad) FROM jsonb_array_elements(r.admissions) ad
     WHERE ad->>'product'='calendar'
       AND ad->'scope'->'account'=catalog->'admission'->'scope'->'account'
       AND ad->'scope'->'server'=catalog->'admission'->'scope'->'server');
 END IF;
 SELECT p.launch_date INTO launch_date FROM public.stock_dividend_launch_policy p;
 IF NOT FOUND THEN
   RAISE EXCEPTION 'dividend launch policy is not bound' USING ERRCODE='22023'; END IF;
 SELECT value INTO action_grant FROM jsonb_array_elements(r.admissions)
  WHERE value->>'product'='actions';
 SELECT value INTO calendar_grant FROM jsonb_array_elements(r.admissions)
  WHERE value->>'product'='calendar';
 IF jsonb_array_length(r.admissions) IS DISTINCT FROM
   (CASE WHEN catalog IS NULL THEN 3 ELSE 1 END) THEN
   RAISE EXCEPTION 'dividend rights missing' USING ERRCODE='22023'; END IF;
 FOR a IN SELECT value FROM jsonb_array_elements(r.admissions) LOOP
   IF NOT coalesce(a->>'state'='approved' AND (a->>'generation')::bigint>0
     AND (a->>'reviewed_at')::timestamptz<=n
     AND (a->>'valid_from')::timestamptz<=n AND n<(a->>'valid_until')::timestamptz
     AND length(a->>'evidence_ref') BETWEEN 1 AND 2048
     AND length(a->>'terms_version') BETWEEN 1 AND 256
     AND length(a->>'attribution') BETWEEN 1 AND 2048
     AND a->'collection_allowed'='true'::jsonb
     AND a->'derived_allowed'='true'::jsonb
     AND (a->>'product'='calendar' OR
       (a->'retention_allowed'='true'::jsonb AND a->'display_allowed'='true'::jsonb))
     AND a->'scope' @> '{"application":"birja","audience":"authenticated-users"}'::jsonb
     AND (catalog IS NOT NULL OR (jsonb_typeof(a->'scope'->'account')='string'
       AND length(a->'scope'->>'account') BETWEEN 1 AND 128
       AND jsonb_typeof(a->'scope'->'server')='string'
       AND length(a->'scope'->>'server') BETWEEN 1 AND 128
       AND a->'scope'->'account'=action_grant->'scope'->'account'
       AND a->'scope'->'server'=action_grant->'scope'->'server'))
     AND a->'scope'->>'feed'=CASE WHEN a->>'product'='actions'
       THEN 'alpaca-corporate-actions' ELSE 'iex' END
     AND a->'scope' @> '{"durable_accounting": true,"backup_restore": true,"retention_mode":
"durable-accounting"}'::jsonb
     AND jsonb_typeof(a->'quota'->'requests_per_minute')='number'
     AND (a->'quota'->>'requests_per_minute')::numeric BETWEEN 1 AND 200
     AND
(a->'quota'->>'requests_per_minute')::numeric=trunc((a->'quota'->>'requests_per_minute')::numeric)
     AND jsonb_typeof(a->'quota'->'symbols_per_request')='number'
     AND (a->'quota'->>'symbols_per_request')::numeric BETWEEN 20 AND 1000
     AND
(a->'quota'->>'symbols_per_request')::numeric=trunc((a->'quota'->>'symbols_per_request')::numeric)
     AND jsonb_typeof(a->'quota'->'max_response_bytes')='number'
     AND (a->'quota'->>'max_response_bytes')::numeric BETWEEN 1 AND 1048576
     AND
(a->'quota'->>'max_response_bytes')::numeric=trunc((a->'quota'->>'max_response_bytes')::numeric)
     AND jsonb_typeof(a->'quota'->'retention_seconds')='number'
     AND (a->'quota'->>'retention_seconds')::numeric BETWEEN 1 AND
       CASE WHEN a->>'product'='actions' THEN 315360000 ELSE 86400 END
     AND
(a->'quota'->>'retention_seconds')::numeric=trunc((a->'quota'->>'retention_seconds')::numeric)
     AND jsonb_typeof(a->'allowed_fields')='array'
     AND jsonb_array_length(a->'allowed_fields') BETWEEN 1 AND 64
     AND NOT EXISTS(SELECT FROM jsonb_array_elements(a->'allowed_fields') fld
       WHERE jsonb_typeof(fld)<>'string' OR length(fld#>>'{}') NOT BETWEEN 1 AND 64)
     AND (SELECT count(DISTINCT fld) FROM jsonb_array_elements(a->'allowed_fields') fld)
       =jsonb_array_length(a->'allowed_fields')
     AND a->'allowed_fields' @> CASE a->>'product'
       WHEN 'actions' THEN '["provider_event_id","symbol","event_type","process_date"]'::jsonb
       WHEN 'reference' THEN '["symbol","name","exchange","provider_asset_id"]'::jsonb
       ELSE '["exchange","session_date","opens_at","closes_at"]'::jsonb END,false)
   THEN RAISE EXCEPTION 'dividend rights unavailable' USING ERRCODE='22023'; END IF;
   IF a->>'product'='actions' AND NOT coalesce(
      a->'scope'->'capabilities' @> '["rest"]'::jsonb
      AND jsonb_typeof(a->'scope'->'capabilities')='array'
      AND jsonb_array_length(a->'scope'->'capabilities') BETWEEN 1 AND 2
      AND NOT EXISTS(SELECT FROM jsonb_array_elements(a->'scope'->'capabilities') cap
        WHERE cap NOT IN ('"rest"'::jsonb,'"replay"'::jsonb))
      AND (NOT a->'scope'->'capabilities' @> '["replay"]'::jsonb OR
        (a->'scope'->'all_us_replay_ingress'='true'::jsonb
          AND a->'scope'->>'replay_region'='us'))
      AND a->'scope'->'rest_symbols' @> to_jsonb(ARRAY[
       'AAPL','MSFT','NVDA','AMZN','GOOGL','META','TSLA','AVGO','AMD','COST',
       'JPM','V','JNJ','PG','KO','XOM','CVX','HD','MCD','DIS'])
      AND jsonb_array_length(a->'scope'->'rest_symbols')=20
      AND (p_verified OR (r.revision).admission_generation=(a->>'generation')::bigint)
      AND (NOT p_verified OR (r.action).admission_generation=(a->>'generation')::bigint),false)
   THEN RAISE EXCEPTION 'dividend action admission changed' USING ERRCODE='22023'; END IF;
   IF a->>'product'='calendar' AND NOT coalesce(
      n<(a->'calendar'->>'review_valid_until')::timestamptz
      AND (a->'calendar'->>'review_valid_until')::timestamptz
        <=(a->>'reviewed_at')::timestamptz+interval '24 hours'
      AND (a->'calendar'->>'coverage_start')::date <= (n AT TIME ZONE 'UTC')::date
      AND (n AT TIME ZONE 'UTC')::date <= (a->'calendar'->>'coverage_end')::date
      AND (a->'calendar'->>'coverage_start')::date
        >=((a->>'reviewed_at')::timestamptz AT TIME ZONE 'UTC')::date-45
      AND (a->'calendar'->>'coverage_end')::date
        <=((a->>'reviewed_at')::timestamptz AT TIME ZONE 'UTC')::date+90
      AND a->'calendar'->'exchanges' @> '["XNYS","XNAS"]'::jsonb
      AND jsonb_array_length(a->'calendar'->'exchanges')=2
      AND length(a->'calendar'->>'version') BETWEEN 1 AND 256
      AND jsonb_typeof(a->'calendar'->'sources')='array'
      AND jsonb_array_length(a->'calendar'->'sources') BETWEEN 2 AND 8
      AND NOT EXISTS(SELECT FROM jsonb_array_elements_text(a->'calendar'->'sources') src
        WHERE src !~ '^https://(www[.])?(nyse[.]com|nasdaq[.]com)([:]443)?(/|$)')
      AND EXISTS(SELECT FROM jsonb_array_elements_text(a->'calendar'->'sources') src
        WHERE src ~ '^https://(www[.])?nyse[.]com([:]443)?(/|$)')
      AND EXISTS(SELECT FROM jsonb_array_elements_text(a->'calendar'->'sources') src
        WHERE src ~ '^https://(www[.])?nasdaq[.]com([:]443)?(/|$)')
      AND jsonb_typeof(a->'calendar'->'overrides')='array'
      AND jsonb_array_length(a->'calendar'->'overrides')<=272,false)
   THEN RAISE EXCEPTION 'dividend calendar unavailable' USING ERRCODE='22023'; END IF;
   IF a->>'product'='calendar' THEN
     IF p_verified AND NOT coalesce(
       ((r.revision).normalized_terms->>'ex_date')::date BETWEEN
         (a->'calendar'->>'coverage_start')::date AND
         (a->'calendar'->>'coverage_end')::date,false) THEN
       RAISE EXCEPTION 'dividend cutoff outside calendar horizon' USING ERRCODE='22023';
     END IF;
     IF (SELECT count(DISTINCT (o->>'exchange',o->>'date'))
         FROM jsonb_array_elements(a->'calendar'->'overrides') o)
        <>jsonb_array_length(a->'calendar'->'overrides') THEN
       RAISE EXCEPTION 'duplicate dividend calendar override' USING ERRCODE='22023'; END IF;
     FOR v IN SELECT value FROM jsonb_array_elements(a->'calendar'->'overrides') LOOP
       IF NOT coalesce(v->>'exchange' IN ('XNYS','XNAS')
         AND (v->>'date')::date BETWEEN (a->'calendar'->>'coverage_start')::date
           AND (a->'calendar'->>'coverage_end')::date
         AND v->>'source' ~ CASE WHEN v->>'exchange'='XNYS'
           THEN '^https://(www[.])?nyse[.]com([:]443)?(/|$)'
           ELSE '^https://(www[.])?nasdaq[.]com([:]443)?(/|$)' END
         AND ((v->>'state'='closed' AND v->>'opens_at' IS NULL AND v->>'closes_at' IS NULL)
           OR (v->>'state'='shortened'
             AND (v->>'opens_at')::timestamptz<(v->>'closes_at')::timestamptz
             AND (v->>'closes_at')::timestamptz-(v->>'opens_at')::timestamptz
               <interval '6 hours 30 minutes'
             AND ((v->>'opens_at')::timestamptz AT TIME ZONE 'America/New_York')::date
               =(v->>'date')::date
             AND ((v->>'closes_at')::timestamptz AT TIME ZONE 'America/New_York')::date
               =(v->>'date')::date
             AND ((v->>'opens_at')::timestamptz AT TIME ZONE 'America/New_York')::time
               =time '09:30'
             AND ((v->>'closes_at')::timestamptz AT TIME ZONE 'America/New_York')::time
               <time '16:00')),false) THEN
         RAISE EXCEPTION 'invalid dividend calendar override' USING ERRCODE='22023'; END IF;
       IF p_verified AND v->>'exchange'=(CASE (r.instrument).listing_exchange
           WHEN 'NASDAQ' THEN 'XNAS' ELSE 'XNYS' END)
         AND (v->>'date')::date=((r.revision).normalized_terms->>'ex_date')::date
         AND (v->>'state'='closed'
           OR (v->>'opens_at')::timestamptz IS DISTINCT FROM (r.cutoff_session).opens_at
           OR (v->>'closes_at')::timestamptz IS DISTINCT FROM (r.cutoff_session).closes_at)
       THEN RAISE EXCEPTION 'dividend cutoff calendar changed' USING ERRCODE='22023'; END IF;
     END LOOP;
   ELSIF a->'calendar'<>'{}'::jsonb THEN
     RAISE EXCEPTION 'unexpected dividend calendar evidence' USING ERRCODE='22023';
   END IF;
 END LOOP;
 terms:=(r.revision).normalized_terms;
 IF p_verified THEN
   IF NOT coalesce((r.revision).classification='supported_dividend'
     AND (catalog IS NOT NULL OR (terms->>'symbol'=(r.coin).symbol
       AND action_grant->'allowed_fields' @> '["currency","rate","ex_date","record_date",
          "payable_date","sub_type","foreign","special","due_bills","dividend_evidence"]'::jsonb))
     AND (r.entitlement).id=p_entitlement AND (r.entitlement).event_id=p_event
     AND (r.entitlement).revision_id=(r.revision).id
     AND (r.entitlement).fingerprint=p_fingerprint AND (r.entitlement).state='eligible'
     AND (r.entitlement).cutoff=(r.cutoff_session).opens_at
     AND (r.entitlement).cutoff=(r.revision).verified_cutoff
     AND (r.action).journal_start_at<=(r.entitlement).cutoff
     AND (r.cutoff_session).calendar_admission_generation=(
       SELECT (ad->>'generation')::bigint FROM jsonb_array_elements(r.admissions) ad
       WHERE ad->>'product'='calendar')
     AND (r.entitlement).cutoff<=n
     AND (r.entitlement).cutoff_rule='exclusive-regular-session-open'
     AND (r.entitlement).units_basis='unit_epoch:'||(r.entitlement).unit_epoch::text
     AND (r.entitlement).eligible_quantity=r.historical_quantity
     AND (r.entitlement).last_movement_sequence=r.historical_sequence
     AND ((r.entitlement).unit_epoch=r.natural_units OR r.boundary_units)
     AND NOT r.unresolved_split
     AND (r.entitlement).eligible_quantity>=0
     AND (r.entitlement).eligible_quantity<1e12
     AND (r.entitlement).eligible_quantity=trunc((r.entitlement).eligible_quantity)
     AND (r.action).health='current' AND (r.action).checked_at<=n
     AND n<(r.action).valid_until
     AND (r.action).coverage_start<=(r.action).covered_until
     AND (r.action).covered_until<=n
     AND (r.action).complete_from<=(r.entitlement).cutoff
     AND (r.action).coverage_start<=(r.entitlement).cutoff
     AND (r.action).covered_until>=(r.entitlement).cutoff
     AND NOT r.held
     AND terms->>'event_type'='cash_dividend' AND terms->>'currency'='USD'
     AND terms->>'subtype'='ordinary' AND terms->'foreign'='false'::jsonb
     AND terms->'special'='false'::jsonb AND terms->'due_bills'='false'::jsonb
     AND terms->'identity_verified'='true'::jsonb AND terms->'dates_verified'='true'::jsonb
     AND terms->'cancelled'='false'::jsonb AND terms->'identity_changed'='false'::jsonb
     AND (terms->>'rate')::numeric>=0 AND (terms->>'rate')::numeric<1e12
     AND scale((terms->>'rate')::numeric)<=8
     AND (terms->>'ex_date')::date<=(terms->>'record_date')::date
     AND (terms->>'record_date')::date<=(terms->>'payable_date')::date
     AND (terms->>'payable_date')::date BETWEEN launch_date
       AND (n AT TIME ZONE 'America/New_York')::date,false)
   OR r.newer
   THEN RAISE EXCEPTION 'dividend target unverified or not due' USING ERRCODE='22023'; END IF;
   proof:=public.stock_dividend_observation(r.revision,r.action,r.instrument,
     (calendar_grant->>'generation')::bigint,coalesce(catalog->'admission',action_grant),catalog,n);
 ELSE
   IF (r.revision).classification='supported_dividend' AND NOT r.held
     AND (r.action).health='current' AND n<(r.action).valid_until
     AND (r.entitlement).event_id=p_event AND (r.entitlement).id=p_entitlement
     AND (r.entitlement).revision_id=(r.revision).id AND (r.entitlement).state='eligible'
     AND NOT r.newer
     AND NOT (
       coalesce((terms->>'payable_date')::date<launch_date OR
         (terms->>'ex_date')::date NOT BETWEEN (calendar_grant->'calendar'->>'coverage_start')::date
         AND (calendar_grant->'calendar'->>'coverage_end')::date,false)
       AND EXISTS(SELECT FROM public.stock_dividend_payments p
         WHERE (p.event_id,p.portfolio_id,p.user_id)=(p_event,r.portfolio_id,r.portfolio_owner)
         AND p.revision_fingerprint<>p_revision
         AND NOT EXISTS(SELECT FROM public.stock_dividend_decisions d
           WHERE (d.payment_id,d.portfolio_id,d.user_id)=(p.id,p.portfolio_id,p.user_id)
           AND d.revision_fingerprint=p_revision AND d.entitlement_id=p_entitlement
           AND d.outcome IN ('applied','verified_no_change')))
     ) THEN
     RAISE EXCEPTION 'dividend hold needs uncertainty' USING ERRCODE='22023';
   END IF;
 END IF;
 result:=to_jsonb(r)||jsonb_build_object('launch_date',launch_date,'observation',proof);
 IF catalog IS NOT NULL THEN result:=result||jsonb_build_object('catalog',catalog); END IF;
 IF p_expected IS NOT NULL AND result IS DISTINCT FROM p_expected THEN
   RAISE EXCEPTION 'dividend authority changed after wait' USING ERRCODE='22023';
 END IF;
 RETURN result;
END $authority$;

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
 IF original.id IS NOT NULL AND original.payable_date NOT BETWEEN
   (SELECT launch_date FROM public.stock_dividend_launch_policy)
   AND (clock_timestamp() AT TIME ZONE 'America/New_York')::date THEN
   RAISE EXCEPTION 'dividend original predates launch or is not due' USING ERRCODE='22023';
 END IF;
 authority:=public.stock_dividend_authority(p_event,p_entitlement,p_revision,p_fingerprint,true,NULL);
 en:=jsonb_populate_record(NULL::public.stock_dividend_entitlements,authority->'entitlement');
 rv:=jsonb_populate_record(NULL::public.stock_action_revisions,authority->'revision');
 IF original.id IS NULL AND en.eligible_quantity=0 THEN
   RAISE EXCEPTION 'dividend has no eligible shares' USING ERRCODE='22023'; END IF;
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
 IF original.payable_date NOT BETWEEN
   (SELECT launch_date FROM public.stock_dividend_launch_policy)
   AND (clock_timestamp() AT TIME ZONE 'America/New_York')::date THEN
   RAISE EXCEPTION 'dividend original predates launch or is not due' USING ERRCODE='22023';
 END IF;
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
