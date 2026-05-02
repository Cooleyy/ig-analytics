"""Cash ledger - chronological GBP cash balance derived from transactions."""
from __future__ import annotations

import pandas as pd


def build_cash_ledger(transactions: pd.DataFrame) -> pd.DataFrame:
    """Return a tidy cash-event DataFrame [timestamp, delta_gbp, balance_gbp, category].

    Sorted ascending by timestamp. `balance_gbp` is the running balance after
    each event. Every row in the input transactions feeds in (every category
    represents real cash movement) so the final balance equals current Funds.
    """
    if transactions.empty:
        return pd.DataFrame(columns=["timestamp", "delta_gbp", "balance_gbp", "category"])

    df = transactions[["timestamp", "amount_gbp", "category"]].copy()
    df = df.rename(columns={"amount_gbp": "delta_gbp"})
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    df["balance_gbp"] = df["delta_gbp"].cumsum()
    return df


def cash_balance_at(cash_ledger: pd.DataFrame, when: pd.Timestamp) -> float:
    """Cash balance in GBP at or before a given timestamp."""
    if cash_ledger.empty:
        return 0.0
    when = pd.Timestamp(when, tz="UTC") if pd.Timestamp(when).tzinfo is None else when
    eligible = cash_ledger[cash_ledger["timestamp"] <= when]
    if eligible.empty:
        return 0.0
    return float(eligible["balance_gbp"].iloc[-1])


def cash_balance_series(
    cash_ledger: pd.DataFrame, grid: pd.DatetimeIndex
) -> pd.Series:
    """Forward-fill cash balance onto a regular time grid.

    If multiple events share a timestamp we keep the last running balance for
    that instant (cumulative sum already encodes prior deltas).
    """
    if cash_ledger.empty:
        return pd.Series(0.0, index=grid, name="cash_gbp")
    last_per_ts = (
        cash_ledger.sort_values("timestamp", kind="stable")
        .groupby("timestamp", as_index=True)["balance_gbp"]
        .last()
        .sort_index()
    )
    full_idx = grid.union(last_per_ts.index)
    s = last_per_ts.reindex(full_idx).ffill().fillna(0.0).reindex(grid)
    s.name = "cash_gbp"
    return s
