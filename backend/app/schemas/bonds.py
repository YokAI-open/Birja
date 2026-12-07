"""Public facts and modeled price displayed for a signed-in bond search."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.services.bond_authority import REGISTERED_BONDS
from app.services.bond_markets import BondMarketState, SessionState
from app.services.bond_qualification import Cohort, PriceModel


class BondMarkOut(BaseModel):
    price_kind: Literal["modeled"]
    model_version: PriceModel
    clean_per_100: Decimal
    source_id: str
    observed_on: date
    valuation_date: date


class BondMarketOut(BaseModel):
    issue_key: str
    issuer: str
    category: Cohort
    coupon_percent: Decimal | None
    maturity_date: date | None
    next_coupon_date: date | None
    minimum_face: Decimal | None
    face_increment: Decimal | None
    price: BondMarkOut | None
    state: str
    market_session: SessionState
    next_open_at: datetime | None
    as_of: datetime
    valid_until: datetime | None

    @classmethod
    def from_state(cls, state: BondMarketState) -> BondMarketOut:
        evidence = state.packet.issue if state.packet is not None else None
        terms = evidence.terms if evidence is not None else None
        price = state.display_price
        registered = REGISTERED_BONDS[state.issue.issue_key]
        return cls(
            issue_key=state.issue.issue_key,
            issuer=registered.issuer,
            category=registered.category,
            coupon_percent=terms.coupon_percent if terms is not None else None,
            maturity_date=terms.maturity_date if terms is not None else None,
            next_coupon_date=state.next_coupon_date,
            minimum_face=terms.minimum_face if terms is not None else None,
            face_increment=terms.face_increment if terms is not None else None,
            price=(
                BondMarkOut(
                    price_kind=price.price_kind,
                    model_version=price.model_version,
                    clean_per_100=price.clean_per_100,
                    source_id=evidence.observation.source_id,
                    observed_on=evidence.observation.observed_on,
                    valuation_date=price.valuation_date,
                )
                if price is not None and evidence is not None
                else None
            ),
            state=state.decision,
            market_session=state.session.state,
            next_open_at=state.session.next_open_at,
            as_of=state.as_of,
            valid_until=state.valid_until,
        )


class BondMarketListOut(BaseModel):
    items: list[BondMarketOut]
