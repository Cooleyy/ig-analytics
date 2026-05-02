"""FIFO engine: partial closes and merged IG market names (same Yahoo ticker)."""
from __future__ import annotations

import pandas as pd
import pytest

from ig_analytics.analysis.fifo import fifo_states_from_trades
from ig_analytics.analysis.metrics import lifetime_pnl_by_ticker
from ig_analytics.portfolio.valuation import ValuationResult


def _minimal_trade_row(
    ts,
    market_name: str,
    qty: int,
    cost_proceeds_gbp: float,
) -> dict:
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


def test_partial_close_realized_and_remaining_cost_basis():
    """DOCN-shaped: buy 400, sell half; realised leg + open cost match FIFO."""
    t0 = pd.Timestamp("2025-06-01 12:00:00", tz="UTC")
    t1 = pd.Timestamp("2025-06-02 12:00:00", tz="UTC")
    tr = pd.DataFrame(
        [
            _minimal_trade_row(t0, "DigitalOcean Holdings Inc", 400, -4_000.0),
            _minimal_trade_row(t1, "DigitalOcean Holdings Inc", -200, 2_500.0),
        ]
    )

    states = fifo_states_from_trades(tr)
    st = states["DOCN"]
    assert st.realized_gbp == pytest.approx(500.0, abs=0.01)
    assert st.open_qty == pytest.approx(200.0)
    assert st.cost_basis_open_gbp == pytest.approx(2_000.0, abs=0.01)

    idx = pd.DatetimeIndex([t1])
    mv = pd.DataFrame([[3_000.0]], index=idx, columns=["DOCN"])
    q_df = pd.DataFrame([[200.0]], index=idx, columns=["DOCN"])
    val = ValuationResult(
        grid=idx,
        total_gbp=pd.Series([3_000.0], index=idx),
        cash_gbp=pd.Series([0.0], index=idx),
        holdings_gbp=mv,
        quantity=q_df,
        prices_native=pd.DataFrame([[15.0]], index=idx, columns=["DOCN"]),
    )
    life = lifetime_pnl_by_ticker(tr, val)
    row = life.loc[life["yahoo"] == "DOCN"].iloc[0]
    assert row["realized_gbp"] == pytest.approx(500.0, abs=0.01)
    assert row["unrealized_gbp"] == pytest.approx(1_000.0, abs=0.01)
    assert row["total_gbp"] == pytest.approx(1_500.0, abs=0.01)


def test_intel_dual_market_names_share_one_fifo_book():
    """Two IG lines for INTC must merge into one chronological FIFO."""
    t0 = pd.Timestamp("2024-01-01", tz="UTC")
    t1 = pd.Timestamp("2024-01-02", tz="UTC")
    t2 = pd.Timestamp("2024-01-03", tz="UTC")
    tr = pd.DataFrame(
        [
            _minimal_trade_row(t0, "Intel Corp (24 Hours)", 100, -1_000.0),
            _minimal_trade_row(t1, "Intel Corp (All Sessions)", 100, -950.0),
            _minimal_trade_row(t2, "Intel Corp (24 Hours)", -50, 600.0),
        ]
    )
    states = fifo_states_from_trades(tr)
    intc_keys = [k for k, v in states.items() if v.yahoo == "INTC"]
    assert len(intc_keys) == 1

    st = states["INTC"]
    assert st.realized_gbp == pytest.approx(100.0, abs=0.01)
    assert st.open_qty == pytest.approx(150.0)


def test_easyjet_rights_spelling_variants_single_fifo_book():
    """IG uses different punctuation for the same rights line; FIFO must not split."""
    t0 = pd.Timestamp("2021-09-13 08:12:00", tz="UTC")
    t1 = pd.Timestamp("2021-10-13 09:10:54", tz="UTC")
    buy_line = "easyJet PLC Rights \x96 Deadline 21/09/21 4:30pm UK Time"
    sell_line = "easyJet PLC Rights Deadline 21/09/21 4:30pm UK Time"
    tr = pd.DataFrame(
        [
            _minimal_trade_row(t0, buy_line, 989, 0.0),
            _minimal_trade_row(t1, sell_line, -989, 2769.2),
        ]
    )

    states = fifo_states_from_trades(tr)
    unpriced = [st for st in states.values() if st.yahoo is None]
    assert len(unpriced) == 1
    st0 = unpriced[0]
    assert st0.open_qty == pytest.approx(0)
    assert st0.realized_gbp == pytest.approx(2769.2, abs=0.01)
    assert sell_line in st0.market_names and buy_line in st0.market_names
