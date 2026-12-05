from copy import deepcopy
from dataclasses import replace
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.services.dividend_source_evidence import (
    DIVIDEND_EVIDENCE_FIELDS,
    current_dividend_evidence,
    featured_dividend_evidence,
)
from app.tasks.stock_catalog_import import _CatalogActionsScope
from tests.test_stock_admission import NOW, action_admitted

REVIEWED_DIVIDEND = {
    "provider_event_id": "74b0b51a-bc38-4a2d-84eb-363df900ce24",
    "provider_asset_id": "asset-orcl",
    "symbol": "ORCL",
    "exchange": "XNYS",
    "catalog_id": "31",
    "listing_id": "79",
    "process_date": "2026-03-09",
    "ex_date": "2026-04-09",
    "record_date": "2026-04-09",
    "payable_date": "2026-04-23",
    "rate": "0.5000",
    "currency": "USD",
    "subtype": "ordinary",
    "foreign": False,
    "special": False,
    "due_bills": False,
    "source": "issuer_exchange",
    "evidence_ref": "review-orcl-01",
    "evidence_digest": "a" * 64,
    "reviewed_at": "2026-03-10T12:00:00+00:00",
    "valid_until": "2026-05-01T00:00:00+00:00",
}


def action_scope():
    return {
        "catalog_id": "31",
        "listing_id": "79",
        "provider_asset_id": "asset-orcl",
        "account": "private",
        "server": "birja",
        "feed": "alpaca-corporate-actions",
        "all_us_replay_ingress": True,
        "replay_region": "us",
        "known_id_recheck": True,
        "rest_symbols": ["ORCL"],
        "history_start": "2026-03-01",
        "future_through": "2026-05-01",
        "mutation_start": "2026-03-01T00:00:00+00:00",
        "requests_per_minute": 8,
        "symbols_per_request": 1,
        "max_response_bytes": 100000,
        "dividend_evidence": [deepcopy(REVIEWED_DIVIDEND)],
    }


def test_catalog_review_packet_can_carry_exact_ordinary_dividend_evidence():
    reviewed = _CatalogActionsScope.model_validate(action_scope()).dividend_evidence
    assert len(reviewed) == 1
    assert str(reviewed[0].rate) == "0.5000"
    assert reviewed[0].provider_event_id == REVIEWED_DIVIDEND["provider_event_id"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("due_bills", True),
        ("due_bills", 0),
        ("currency", ""),
        ("rate", "1e-99"),
        ("rate", 0.5),
        ("catalog_id", "32"),
        ("listing_id", "80"),
        ("provider_asset_id", "asset-other"),
        ("ex_date", "2026-06-01"),
        ("record_date", "2026-02-31"),
        ("evidence_ref", "https://example.test/unreviewed"),
        ("valid_until", "2026-03-01T00:00:00+00:00"),
    ],
)
def test_catalog_review_packet_rejects_bad_terms_and_other_issue(field, value):
    scope = action_scope()
    scope["dividend_evidence"][0][field] = value
    with pytest.raises(ValidationError):
        _CatalogActionsScope.model_validate(scope)


def test_current_review_is_event_scoped_and_excludes_expired_or_duplicate_evidence():
    entry = deepcopy(REVIEWED_DIVIDEND)
    entry.update(
        reviewed_at=(NOW - timedelta(days=1)).isoformat(),
        valid_until=(NOW + timedelta(days=1)).isoformat(),
    )
    duplicate = entry | {"provider_event_id": "74b0b51a-bc38-4a2d-84eb-363df900ce25"}
    expired = REVIEWED_DIVIDEND | {"provider_event_id": "74b0b51a-bc38-4a2d-84eb-363df900ce26"}
    records = [entry, expired, duplicate, duplicate | {"due_bills": True}, None]
    current = current_dividend_evidence(records, reviewed_at=NOW, at=NOW)
    assert tuple(item.provider_event_id for item in current) == (entry["provider_event_id"],)
    assert not current_dividend_evidence(records * 30, reviewed_at=NOW, at=NOW)


def test_featured_review_requires_current_account_and_exact_retained_fields():
    authority = action_admitted()
    entry = {
        key: value
        for key, value in REVIEWED_DIVIDEND.items()
        if key
        not in {
            "catalog_id",
            "listing_id",
        }
    }
    entry.update(
        symbol="AAPL",
        exchange="XNAS",
        reviewed_at=(NOW - timedelta(days=1)).isoformat(),
        valid_until=(NOW + timedelta(days=1)).isoformat(),
    )
    selected = replace(
        authority,
        scope={**authority.scope, "dividend_evidence": [entry]},
        allowed_fields=sorted(set(authority.allowed_fields) | DIVIDEND_EVIDENCE_FIELDS),
    )
    opts = {"account": "birja", "server": "birja", "at": NOW}
    assert len(featured_dividend_evidence(selected, **opts)) == 1
    assert not featured_dividend_evidence(selected, **(opts | {"account": "another"}))
    for changed in (
        replace(selected, derived_allowed=False),
        replace(selected, retention_allowed=False),
        replace(selected, valid_until=NOW),
        replace(selected, scope={**selected.scope, "backup_restore": False}),
        replace(selected, allowed_fields=authority.allowed_fields),
    ):
        assert not featured_dividend_evidence(changed, **opts)
