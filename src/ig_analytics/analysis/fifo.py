"""Unified FIFO costing in GBP from trade fills (cost_proceeds_gbp).

All fills sharing the same fungible Yahoo ticker are merged chronologically —
multiple IG `market_name` lines (e.g. Intel 24 Hours vs All Sessions) share one
cost basis book.

Rights / ephemeral instruments mapped to ``yahoo=None`` are bucketed separately
under a synthetic key so they don't corrupt priced tickers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from ig_analytics.portfolio.symbols import resolve as resolve_symbol


def _canonical_unpriced_fifo_label(market_name: str) -> str:
    """Collapse IG spelling variants of the same unpriced instrument into one FIFO bucket.

    Corporate-action lines sometimes differ only by punctuation (en dash vs nothing,
    extra spaces). Without this, BUY and SELL for the same rights issue land in
    different buckets so one shows a phantom open position.
    """
    s = " ".join(market_name.split())
    if s.startswith("easyJet PLC Rights") and "21/09/21" in s:
        return "easyJet PLC Rights Deadline 21/09/21 4:30pm UK Time"
    return s


def _fifo_bucket_key(market_name: str) -> tuple[str, str | None]:
    """Returns (fifo_key, yahoo_or_None)."""
    sym = resolve_symbol(market_name)
    if sym.yahoo:
        return (sym.yahoo, sym.yahoo)
    canonical = _canonical_unpriced_fifo_label(market_name)
    return (f"__unpriced__::{canonical}", None)


def _consume_sells(
    lots: list[list[float]],
    remaining: int,
    proceeds_per_share: float,
    realized_acc: float,
) -> tuple[float, int]:
    """Match sell quantity against the front of the FIFO queue; return (new_realized, remaining)."""
    r = realized_acc
    while remaining > 0 and lots:
        lot_qty, lot_cost = lots[0]
        take = min(lot_qty, remaining)
        r += take * (proceeds_per_share - lot_cost)
        lot_qty -= take
        remaining -= take
        if lot_qty <= 1e-9:
            lots.pop(0)
        else:
            lots[0][0] = lot_qty
    if remaining > 0:
        r += remaining * proceeds_per_share
    return r, remaining


@dataclass
class FifoState:
    """Post-walk FIFO state for one fungible bucket (Yahoo ticker or synthetic)."""

    fifo_key: str
    yahoo: str | None
    realized_gbp: float = 0.0
    lots: list[list[float]] = field(default_factory=list)
    total_buy_qty: int = 0
    total_sell_qty: int = 0
    fill_count: int = 0
    market_names: set[str] = field(default_factory=set)

    @property
    def open_qty(self) -> float:
        return float(sum(q for q, _ in self.lots))

    @property
    def cost_basis_open_gbp(self) -> float:
        return sum(q * c for q, c in self.lots)


def fifo_states_from_trades(trades: pd.DataFrame) -> dict[str, FifoState]:
    """Run chronological FIFO across all fills, grouped by Yahoo (merged names)."""
    if trades.empty:
        return {}

    states: dict[str, FifoState] = {}

    grouped = trades.sort_values("timestamp", kind="stable")
    for _, t in grouped.iterrows():
        market = str(t["market_name"])
        fifo_key, yahoo = _fifo_bucket_key(market)
        st = states.get(fifo_key)
        if st is None:
            st = FifoState(fifo_key=fifo_key, yahoo=yahoo)
            states[fifo_key] = st
        st.market_names.add(market)

        qty = int(t["quantity"])
        gbp = float(t["cost_proceeds_gbp"])
        st.fill_count += 1

        if qty > 0:
            st.lots.append([float(qty), -gbp / qty])
            st.total_buy_qty += qty
        elif qty < 0:
            remaining = -qty
            proceeds_per_share = gbp / remaining if remaining else 0.0
            st.realized_gbp, _ = _consume_sells(
                st.lots,
                remaining,
                proceeds_per_share,
                st.realized_gbp,
            )
            st.total_sell_qty += -qty

    return states


def gross_buy_notional_abs_gbp(trades: pd.DataFrame, fifo_key: str) -> float:
    """Sum of abs(cost_proceeds_gbp) on buy fills in this FIFO bucket (`total_pct` denominator)."""
    if trades.empty:
        return 0.0

    total = 0.0
    for _, t in trades.sort_values("timestamp", kind="stable").iterrows():
        fk, _ = _fifo_bucket_key(str(t["market_name"]))
        if fk != fifo_key or int(t["quantity"]) <= 0:
            continue
        total += abs(float(t["cost_proceeds_gbp"]))
    return total
