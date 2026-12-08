"""Reviewed synthetic schedules for isolated trade and payment tests."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.schemas.bond_trades import BondTradeConfirmation, BondTradeReceipt, BondTradeRequest
from app.services import bond_markets, bond_trading
from app.services.bond_authority import NEW_YORK, BondInputPacket
from app.services.bond_payment_rules import (
    ContractReviewPacket,
    ContractSchedule,
    derive_contract_schedule,
)
from app.services.bond_qualification import Cohort, terms_revision
from app.services.portfolios import OwnedActivePortfolio

BOND_ARCHIVE = Path(__file__).resolve().parent.parent.parent / (
    ".planning/phases/28-qualify-bond-sources-and-prices/28-QUALIFICATION-INPUTS.json"
)


def archived_contract_payload(cohort, *, archive: Path = BOND_ARCHIVE):
    row = next(
        row
        for row in json.loads(archive.read_bytes())["issues"]
        if row["terms"]["cohort"] == cohort
    )
    return {
        "schema_version": 1,
        "terms": row["terms"],
        "terms_sources": row["terms_sources"],
        "review_scope": "terms_payments_and_retention",
        "banking_calendar": {
            "kind": "federal_reserve" if cohort == "treasury" else "new_york_banking",
            "source": {
                "publisher": "Reviewed fixture calendar",
                "source_url": (
                    "https://www.frbservices.org/about/holiday-schedules/"
                    if cohort == "treasury"
                    else "https://www.nysenate.gov/legislation/laws/GCN/24"
                ),
                "source_version": "phase-28-fixture",
                "sha256": "a" * 64,
                "locator": "Verified closure days affecting the fixture",
                "scope_reference": row["terms_sources"][0]["scope_reference"],
            },
            "coverage_start": "2026-04-30",
            "coverage_end": "2030-11-20",
            "closed_dates": ["2027-10-11", "2028-10-09", "2029-10-08"]
            if cohort == "treasury"
            else [],
        },
    }


def reviewed_packet(payload):
    packet = ContractReviewPacket.model_validate_json(json.dumps(payload))
    revision = terms_revision(packet)
    payload["terms"]["terms_revision"] = revision
    payload["terms"]["review"]["terms_revision"] = revision
    return ContractReviewPacket.model_validate_json(json.dumps(payload))


def contract_for_quote(
    packet: BondInputPacket, *, archive: Path = BOND_ARCHIVE
) -> ContractReviewPacket:
    payload = archived_contract_payload(packet.issue.terms.cohort, archive=archive)
    quote = packet.model_dump(mode="json")["issue"]
    payload.update(terms=quote["terms"], terms_sources=quote["terms_sources"])
    return ContractReviewPacket.model_validate_json(json.dumps(payload))


def _months(day: date, count: int) -> date:
    year, month = divmod(12 * day.year + day.month - 1 + count, 12)
    return date(year, month + 1, day.day)


def _weekday(day: date, direction: int) -> date:
    while day.weekday() > 4:
        day += timedelta(days=direction)
    return day


def _ny(day: date, hour: int) -> datetime:
    return datetime.combine(day, time(hour), NEW_YORK).astimezone(UTC)


def _coupon_row(cohort: Cohort, nominal: date) -> dict[str, str]:
    due = _weekday(nominal, 1)
    if cohort == "treasury":
        cutoff = due
        for _ in range(4):
            cutoff = _weekday(cutoff - timedelta(days=1), -1)
        at = _ny(cutoff, 0)
    else:
        at = _ny(nominal - timedelta(days=15), 17)
    return {
        "nominal_date": nominal.isoformat(),
        "payment_date": due.isoformat(),
        "entitlement_cutoff": at.isoformat(),
    }


def renew_contract(entry: ContractReviewPacket, clock: datetime) -> ContractReviewPacket:
    payload = entry.model_dump(mode="json")
    payload["terms"]["review"].update(
        reviewed_at=(clock - timedelta(minutes=1)).isoformat(),
        valid_until=(clock + timedelta(days=28)).isoformat(),
    )
    return reviewed_packet(payload)


@dataclass(frozen=True)
class ControlledBond:
    entry_contract: ContractReviewPacket
    current_contract: ContractReviewPacket
    schedule: ContractSchedule
    buy_at: datetime
    observed_at: datetime

    @property
    def issue_key(self) -> str:
        return self.entry_contract.issue_key


def controlled_bond(
    cohort: Cohort,
    database_now: datetime,
    *,
    mature: bool = False,
    coupon_percent: Decimal | None = None,
    archive: Path = BOND_ARCHIVE,
) -> ControlledBond:
    """Make the first coupon due before the real DB clock; optionally make it final."""
    calendar_day = database_now.astimezone(NEW_YORK).date() - timedelta(days=4)
    nominal = calendar_day.replace(day=min(calendar_day.day, 28))
    issue = _months(nominal, -6)
    maturity = nominal if mature else _months(nominal, 6)
    buy_day = nominal - timedelta(days=46)
    if cohort == "corporate":
        buy_day = buy_day.replace(day=4)
    buy_at = _ny(_weekday(buy_day, 1), 11)
    payload = archived_contract_payload(cohort, archive=archive)
    payload["banking_calendar"].update(
        source={**payload["banking_calendar"]["source"], "source_version": "controlled-fixture"},
        coverage_start=issue.isoformat(),
        coverage_end=(maturity + timedelta(days=8)).isoformat(),
        closed_dates=[],
    )
    payload["terms_sources"][0]["source_version"] = "controlled-fixture"
    terms = payload["terms"]
    rate = str(coupon_percent) if coupon_percent is not None else terms["coupon_percent"]
    terms.update(
        dated_date=issue.isoformat(),
        issue_date=issue.isoformat(),
        first_coupon_date=nominal.isoformat(),
        maturity_date=maturity.isoformat(),
        coupon_percent=rate,
        schedule=[_coupon_row(cohort, day) for day in sorted({nominal, maturity})],
    )
    terms["review"].update(
        reviewed_at=(buy_at - timedelta(hours=2)).isoformat(),
        valid_until=(buy_at + timedelta(days=28)).isoformat(),
    )
    if cohort == "treasury":
        original = terms["treasury_rows"][0]
        terms["treasury_rows"] = [
            {
                **original,
                "issue_date": terms["issue_date"],
                "dated_date": terms["dated_date"],
                "maturity_date": terms["maturity_date"],
                "first_coupon_date": terms["first_coupon_date"],
                "coupon_percent": rate,
            }
        ]
    entry = reviewed_packet(payload)
    current = renew_contract(entry, database_now)
    return ControlledBond(
        entry, current, derive_contract_schedule(current, as_of=database_now), buy_at, database_now
    )


def controlled_quote(
    contract: ContractReviewPacket, as_of: datetime, *, archive: Path = BOND_ARCHIVE
) -> BondInputPacket:
    """Re-date the archived benchmark and order evidence for just the test session."""
    row = next(
        row
        for row in json.loads(archive.read_bytes())["issues"]
        if row["terms"]["cohort"] == contract.terms.cohort
    )
    day = as_of.astimezone(NEW_YORK).date()
    corporate = contract.terms.cohort == "corporate"
    observed = day.replace(day=1) - timedelta(days=1) if corporate else day - timedelta(days=1)
    if not corporate:
        observed = _weekday(observed, -1)
    end = day + timedelta(days=31)
    proof = contract.model_dump(mode="json")
    row.update(terms=proof["terms"], terms_sources=proof["terms_sources"])
    row["observation"].update(
        observed_on=observed.isoformat(), acquired_at=(as_of - timedelta(hours=1)).isoformat()
    )
    if not corporate:
        # The retained archive observed only 2- and 3-year tenors. Synthetic short
        # maturities exercise the same interpolation with an explicit shorter node.
        points = [{"tenor_years": "0.08333333", "rate_percent": "4.50"}]
        points.extend(row["observation"]["points"])
        digest = sha256(json.dumps(points, sort_keys=True).encode()).hexdigest()
        row["observation"].update(points=points, digest=digest)
        row["benchmark"]["sha256"] = digest
    row["observation"]["use_review"].update(
        reviewed_at=(as_of - timedelta(hours=2)).isoformat(),
        valid_until=(as_of + timedelta(days=28)).isoformat(),
    )
    row["policy"].update(
        coverage_start=observed.isoformat(),
        coverage_end=end.isoformat(),
        business_days=[
            slot.isoformat()
            for offset in range((end - observed).days + 1)
            if (slot := observed + timedelta(days=offset)).weekday() < 5
        ],
    )
    return BondInputPacket.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "issue": row,
                "order_calendar": {
                    "version": "controlled-fixture",
                    "source_url": "https://www.sifma.org/resources/guidelines/holiday-schedule",
                    "reviewed_at": (as_of - timedelta(hours=2)).isoformat(),
                    "valid_until": (as_of + timedelta(days=28)).isoformat(),
                    "coverage_start": day.isoformat(),
                    "coverage_end": end.isoformat(),
                    "closed_dates": [],
                    "early_closes": [],
                },
            }
        )
    )


async def fill_bond(
    factory: async_sessionmaker[AsyncSession],
    portfolio: OwnedActivePortfolio,
    issue_key: str,
    settings: Settings,
    as_of: datetime,
    *,
    face: str,
    side: str = "buy",
) -> BondTradeReceipt:
    with patch.object(bond_markets, "bond_clock", lambda: as_of):
        async with factory() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            draft = await bond_trading.preview(
                db,
                portfolio=portfolio,
                issue_key=issue_key,
                order=BondTradeRequest.model_validate({"side": side, "face": face}),
                settings=settings,
            )
        async with factory() as db:
            await db.execute(text("SET LOCAL ROLE birja_app"))
            receipt, created = await bond_trading.execute(
                db,
                portfolio=portfolio,
                issue_key=issue_key,
                order=BondTradeConfirmation.model_validate(
                    {
                        "side": side,
                        "face": face,
                        "preview_token": draft.preview_token,
                        "idempotency_key": uuid4(),
                    }
                ),
                settings=settings,
            )
    assert created
    return receipt
