"""Position ledger - per-ticker share-quantity timeline derived from trades."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .symbols import Symbol, resolve


@dataclass(frozen=True)
class TickerKey:
    """A symbol resolved from one or more IG market names."""

    market_name: str
    symbol: Symbol


def build_position_ledger(trades: pd.DataFrame) -> pd.DataFrame:
    """Return per-trade position deltas with resolved symbol info.

    Output columns:
        timestamp, market_name, yahoo, currency, qty_delta, qty_after,
        price_native, conversion_rate, cost_proceeds_gbp
    """
    if trades.empty:
        return pd.DataFrame(
            columns=[
                "timestamp",
                "market_name",
                "yahoo",
                "currency",
                "qty_delta",
                "qty_after",
                "price_native",
                "conversion_rate",
                "cost_proceeds_gbp",
            ]
        )

    rows = []
    for _, t in trades.iterrows():
        sym = resolve(t["market_name"])
        rows.append(
            {
                "timestamp": t["timestamp"],
                "market_name": t["market_name"],
                "yahoo": sym.yahoo,
                "currency": sym.currency,
                "qty_delta": int(t["quantity"]),
                "price_native": float(t["price_native"]),
                "conversion_rate": float(t["conversion_rate"]),
                "cost_proceeds_gbp": float(t["cost_proceeds_gbp"]),
            }
        )

    out = pd.DataFrame(rows).sort_values("timestamp", kind="stable").reset_index(drop=True)
    # qty_after is the running total per yahoo ticker
    out["qty_after"] = out.groupby("yahoo", dropna=False)["qty_delta"].cumsum()
    return out


def positions_at(position_ledger: pd.DataFrame, when: pd.Timestamp) -> pd.DataFrame:
    """Return the positions held at `when` as a DataFrame [yahoo, currency, quantity].

    Only includes tickers with non-zero quantity.
    """
    if position_ledger.empty:
        return pd.DataFrame(columns=["yahoo", "currency", "quantity"])
    when = pd.Timestamp(when, tz="UTC") if pd.Timestamp(when).tzinfo is None else when
    elig = position_ledger[position_ledger["timestamp"] <= when]
    if elig.empty:
        return pd.DataFrame(columns=["yahoo", "currency", "quantity"])
    snap = (
        elig.groupby(["yahoo", "currency"], dropna=False)["qty_delta"]
        .sum()
        .reset_index()
        .rename(columns={"qty_delta": "quantity"})
    )
    snap = snap[snap["quantity"] != 0].reset_index(drop=True)
    return snap


def quantity_panel(
    position_ledger: pd.DataFrame, grid: pd.DatetimeIndex
) -> pd.DataFrame:
    """Wide DataFrame of share quantity per yahoo ticker over the time grid.

    Columns are yahoo tickers; index is `grid`. Forward-filled.
    """
    if position_ledger.empty:
        return pd.DataFrame(index=grid)

    deltas = position_ledger[position_ledger["yahoo"].notna()].copy()
    if deltas.empty:
        return pd.DataFrame(index=grid)

    pivot = (
        deltas.pivot_table(
            index="timestamp",
            columns="yahoo",
            values="qty_delta",
            aggfunc="sum",
            fill_value=0,
        )
        .sort_index()
        .cumsum()
    )
    full_idx = grid.union(pivot.index)
    panel = pivot.reindex(full_idx).ffill().fillna(0).reindex(grid).astype(float)
    panel.columns.name = None
    return panel
