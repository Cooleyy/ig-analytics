"""Plotly builders smoke tests."""

from __future__ import annotations

import pandas as pd
import pytest

from ig_analytics.analysis.metrics import lifetime_pnl_by_ticker
from ig_analytics.charts.builders import lifetime_pnl_bar_chart
from ig_analytics.portfolio.valuation import ValuationResult


def _trade(ts, market_name: str, qty: int, cost_proceeds_gbp: float) -> dict:
    return {
        "timestamp": ts,
        "market_name": market_name,
        "direction": "BUY" if qty > 0 else "SELL",
        "quantity": qty,
        "price_quoted": 0.0,
        "price_native": 0.0,
        "currency": "USD",
        "consideration": 0.0,
        "commission": 0.0,
        "charges": 0.0,
        "cost_proceeds_gbp": cost_proceeds_gbp,
        "conversion_rate": 1.0,
        "order_type": "",
        "venue_id": "",
        "settlement_date": ts,
        "order_id": "",
    }


def test_lifetime_pnl_chart_total_bar_matches_fifo_sum():
    t0 = pd.Timestamp("2025-06-01 12:00:00", tz="UTC")
    tr = pd.DataFrame(
        [_trade(t0, "DigitalOcean Holdings Inc", 100, -1000.0)]
    )

    idx = pd.DatetimeIndex([t0])
    val = ValuationResult(
        grid=idx,
        total_gbp=pd.Series([800.0], index=idx),
        cash_gbp=pd.Series([0.0], index=idx),
        holdings_gbp=pd.DataFrame([[800.0]], index=idx, columns=["DOCN"]),
        quantity=pd.DataFrame([[100.0]], index=idx, columns=["DOCN"]),
        prices_native=pd.DataFrame([[8.0]], index=idx, columns=["DOCN"]),
    )

    life = lifetime_pnl_by_ticker(tr, val)
    expected_roll = float(life["total_gbp"].sum())

    fig = lifetime_pnl_bar_chart(tr, val)
    bar_y = fig.data[0].y
    bar_x = fig.data[0].x

    assert bar_y[-1] == "TOTAL"
    assert pytest.approx(bar_x[-1], abs=0.01) == expected_roll
    assert pytest.approx(bar_x[-1], abs=0.01) == life.loc[life["yahoo"] == "DOCN", "total_gbp"].iloc[0]
