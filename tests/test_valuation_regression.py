"""End-to-end valuation regression test.

This test hits the network (yfinance) so it's marked `slow` and can be
skipped in offline runs. It verifies:

  - cash balance reconciles exactly to IG's funds figure
  - per-position quantities match the IG screenshot
  - holdings GBP total near IG positions line (within ~£400; residual is
    Yahoo EOD FX + quote timing vs IG's consolidated cross-rate).
  - total account value near IG total (within ~£500 for the same reason).
"""
from __future__ import annotations

import os
import socket

import pytest

from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.valuation import value_over_time

EXPECTED_TOTAL = 166_730.90
EXPECTED_POSITIONS_GBP = 150_400.78
EXPECTED_CASH = 16_330.12
EXPECTED_QUANTITIES = {
    "ISFD.L": 2130,
    "GOOGL": 60,
    "NET": 100,
    "DOCN": 200,
    "INTC": 200,
    "CSPX.L": 55,
    "IEUX.L": 217,
    "CRSP": 175,
    "RIVN": 570,
    "RDDT": 50,
    "UB03.L": 61,
    "VFEM.DE": 92,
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


def test_holdings_gbp_near_ig_positions_line(valuation_today):
    """Open positions GBP total should track IG after correct share-class mapping."""
    _, _, val = valuation_today
    holdings = float(val.holdings_gbp.iloc[-1].sum())
    assert abs(holdings - EXPECTED_POSITIONS_GBP) < 400.0, (
        f"Holdings £{holdings:,.2f} vs IG positions £{EXPECTED_POSITIONS_GBP:,.2f}"
    )


def test_total_value_near_ig_screenshot(valuation_today):
    """Tight band: residual is Yahoo EOD vs IG consolidated FX, not wrong tickers."""
    _, _, val = valuation_today
    today_total = float(val.total_gbp.iloc[-1])
    assert abs(today_total - EXPECTED_TOTAL) < 500.0, (
        f"Total £{today_total:,.2f} vs IG £{EXPECTED_TOTAL:,.2f}"
    )
