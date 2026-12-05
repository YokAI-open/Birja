"""Check launch-bound cash authority on disposable PostgreSQL."""

from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.test_portfolio_dividend_authority import apply, balances
from tests.test_portfolio_dividend_authority import dividend_portfolio_case as dividend_portfolio_case


async def test_prelaunch_payable_leaves_active_portfolio_unchanged(dividend_portfolio_case):
    conn, targets = dividend_portfolio_case
    await conn.execute(
        text("""
            INSERT INTO public.stock_dividend_launch_policy(singleton,launch_date,bound_at)
            SELECT true, (n.at AT TIME ZONE 'America/New_York')::date, n.at
            FROM (SELECT clock_timestamp() AS at) n
        """)
    )
    with pytest.raises(DBAPIError, match="dividend target unverified or not due"):
        await apply(conn, targets[0])
    assert await balances(conn, targets) == [Decimal(100)] * 3
    assert await conn.scalar(text("SELECT count(*) FROM public.stock_dividend_payments")) == 0
