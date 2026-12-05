from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.tasks.stock_catalog_import import _CatalogActionsScope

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
