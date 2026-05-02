"""End-to-end valuation regression test.

This test hits the network (yfinance) so it's marked `slow` and can be
skipped in offline runs. It verifies:

  - cash balance reconciles exactly to IG's funds figure
  - per-position quantities match the IG screenshot
  - total account value is within 5% of IG's reported total (gap explained
    by FX timing - see README)
"""
from __future__ import annotations

import os
import socket

import pytest

from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.valuation import value_over_time

EXPECTED_TOTAL = 166_730.90
EXPECTED_CASH = 16_330.12
EXPECTED_QUANTITIES = {
    "ISF.L": 2130, "GOOGL": 60, "NET": 100, "DOCN": 200, "INTC": 200,
    "CSPX.L": 55, "IEUX.L": 217, "CRSP": 175, "RIVN": 570, "RDDT": 50,
    "UB03.L": 61, "VFEM.L": 92,
}


def _have_network() -> bool:
    if os.getenv("IG_ANALYTICS_OFFLINE") == "1":
        return False
    try:
        socket.create_connection(("query1.finance.yahoo.com", 443), timeout=3).close()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(
    not _have_network(),
    reason="needs network access to Yahoo Finance",
)


@pytest.fixture(scope="module")
def valuation_today():
    tx = parse_transactions()
    tr = parse_trades()
    return tx, tr, value_over_time(tx, tr, freq="1d")


def test_cash_balance_matches_funds(valuation_today):
    _, _, val = valuation_today
    assert float(val.cash_gbp.iloc[-1]) == pytest.approx(EXPECTED_CASH, abs=0.01)


@pytest.mark.parametrize("ticker, qty", sorted(EXPECTED_QUANTITIES.items()))
def test_position_quantities(valuation_today, ticker, qty):
    _, _, val = valuation_today
    assert float(val.quantity[ticker].iloc[-1]) == qty


def test_total_value_within_5pct_of_screenshot(valuation_today):
    """Allow up to 5% drift to absorb FX timing differences (see README)."""
    _, _, val = valuation_today
    today_total = float(val.total_gbp.iloc[-1])
    diff = abs(today_total - EXPECTED_TOTAL)
    assert diff / EXPECTED_TOTAL < 0.05, (
        f"Total value {today_total:,.2f} differs from screenshot {EXPECTED_TOTAL:,.2f} "
        f"by {diff:,.2f} ({diff / EXPECTED_TOTAL:+.1%})"
    )
