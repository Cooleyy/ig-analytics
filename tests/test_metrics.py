"""Tests for analysis.metrics (no network)."""
from __future__ import annotations

import pytest

from ig_analytics.analysis.metrics import (
    cashflow_summary,
    realized_pnl_per_ticker,
)
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions


def test_cashflow_summary_against_real_data():
    tx = parse_transactions()
    cf = cashflow_summary(tx)
    assert cf.deposits == pytest.approx(102_999.45, abs=0.01)
    assert cf.withdrawals == 0.0
    assert cf.net_deposits == pytest.approx(102_999.45, abs=0.01)
    assert cf.dividends == pytest.approx(1_235.40, abs=0.01)
    assert cf.interest == pytest.approx(284.81, abs=0.01)
    assert cf.commissions == pytest.approx(-487.85, abs=0.01)


def test_realized_pnl_for_closed_corsair_round_trip():
    """Corsair: BUY 325 @ -£3,622.77; SELL 325 -> +£2,698.14 -> realized -£924.63."""
    tr = parse_trades()
    realized = realized_pnl_per_ticker(tr)
    corsair = realized[realized["market_name"] == "Corsair Gaming Inc"].iloc[0]
    assert corsair["total_buy_qty"] == 325
    assert corsair["total_sell_qty"] == 325
    assert corsair["total_realized_gbp"] == pytest.approx(-924.63, abs=0.01)


def test_realized_pnl_for_easyjet():
    """easyJet had several round-trip trades; lifetime realized P&L is ~ -£2,324.71."""
    tr = parse_trades()
    realized = realized_pnl_per_ticker(tr)
    ezj = realized[realized["market_name"] == "easyJet PLC"].iloc[0]
    # Should be fully closed
    assert ezj["total_buy_qty"] == ezj["total_sell_qty"]
    # Realized P&L should be reasonably negative (per CLI summary)
    assert ezj["total_realized_gbp"] == pytest.approx(-2_324.71, abs=1.0)
