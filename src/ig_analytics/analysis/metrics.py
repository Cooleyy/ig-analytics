"""Top-level summary metrics derived from the parsed CSVs + valuation."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ig_analytics.analysis.fifo import fifo_states_from_trades, gross_buy_notional_abs_gbp
from ig_analytics.portfolio.valuation import ValuationResult


@dataclass(frozen=True)
class CashflowSummary:
    """Lifetime totals (in GBP) split by category."""

    deposits: float
    withdrawals: float
    net_deposits: float
    dividends: float
    interest: float
    commissions: float
    taxes: float
    custody_fees: float
    other_fees: float

    @property
    def total_costs(self) -> float:
        """Lifetime costs that drag on returns (negative numbers reported as positive)."""
        return -(self.commissions + self.taxes + self.custody_fees + self.other_fees)


def cashflow_summary(transactions: pd.DataFrame) -> CashflowSummary:
    """Aggregate by category to give the headline cashflow figures."""
    by_cat = transactions.groupby("category", observed=True)["amount_gbp"].sum()

    cash_in = float(by_cat.get("cash_in", 0.0))
    cash_out = float(by_cat.get("cash_out", 0.0))
    deposits = max(cash_in, 0.0)
    withdrawals = -min(cash_out, 0.0)  # withdrawals reported positive

    return CashflowSummary(
        deposits=deposits,
        withdrawals=withdrawals,
        net_deposits=cash_in + cash_out,
        dividends=float(by_cat.get("dividend", 0.0)),
        interest=float(by_cat.get("interest", 0.0)),
        commissions=float(by_cat.get("commission", 0.0)),
        taxes=float(by_cat.get("tax", 0.0)),
        custody_fees=float(by_cat.get("custody_fee", 0.0)),
        other_fees=float(by_cat.get("other", 0.0) + by_cat.get("fx_fee", 0.0)),
    )


@dataclass(frozen=True)
class PortfolioReturns:
    """Headline P&L figures."""

    deposits_in: float             # net new money put in (deposits - withdrawals)
    current_value: float           # today's total account value in GBP
    total_pnl: float               # current_value - deposits_in
    total_pnl_pct: float           # total_pnl / deposits_in
    realized_pnl_gbp: float        # sum of FIFO realised across fungible buckets
    unrealized_pnl_gbp: float      # current holdings value - FIFO cost basis of remaining shares


def realized_pnl_per_ticker(trades: pd.DataFrame) -> pd.DataFrame:
    """Per-Yahoo-ticker FIFO realised P&L (GBP).

    All IG ``market_name`` lines that resolve to the same Yahoo symbol share one
    FIFO book (chronological). Rights / instruments without a Yahoo price map are
    listed under synthetic keys.

    Returns DataFrame
    ``[yahoo_display, market_names, total_realized_gbp, fills, total_buy_qty, total_sell_qty]``.
    """

    states = fifo_states_from_trades(trades)
    if not states:
        return pd.DataFrame(
            columns=[
                "yahoo",
                "market_names",
                "total_realized_gbp",
                "fills",
                "total_buy_qty",
                "total_sell_qty",
            ]
        )

    rows = []
    for st in states.values():
        y_disp = st.yahoo if st.yahoo else "(unpriced)"
        rows.append(
            {
                "yahoo": y_disp,
                "market_names": "; ".join(sorted(st.market_names)),
                "total_realized_gbp": st.realized_gbp,
                "fills": st.fill_count,
                "total_buy_qty": st.total_buy_qty,
                "total_sell_qty": st.total_sell_qty,
                "fifo_key": st.fifo_key,
                "yahoo_raw": st.yahoo,
            }
        )
    df = pd.DataFrame(rows).sort_values("total_realized_gbp", ascending=False).reset_index(drop=True)
    return df


def unrealized_pnl_per_ticker(
    trades: pd.DataFrame, valuation: ValuationResult
) -> pd.DataFrame:
    """Per-Yahoo-ticker unrealized P&L = current GBP value minus FIFO remaining cost."""

    states = fifo_states_from_trades(trades)
    if not states or valuation.holdings_gbp.empty:
        return pd.DataFrame(
            columns=["yahoo", "quantity", "market_value_gbp", "cost_basis_gbp",
                     "unrealized_pnl_gbp", "unrealized_pnl_pct"]
        )

    last_holdings = valuation.holdings_gbp.iloc[-1]
    last_qty = valuation.quantity.iloc[-1]

    rows = []
    for st in states.values():
        if st.yahoo is None or st.open_qty < 1e-6:
            continue
        yh = st.yahoo
        cost_basis = st.cost_basis_open_gbp
        market_value = float(last_holdings.get(yh, 0.0))
        qty = float(last_qty.get(yh, st.open_qty))
        u_pnl = market_value - cost_basis
        u_pnl_pct = (u_pnl / cost_basis) if cost_basis else float("nan")
        rows.append(
            {
                "yahoo": yh,
                "quantity": qty,
                "market_value_gbp": market_value,
                "cost_basis_gbp": cost_basis,
                "unrealized_pnl_gbp": u_pnl,
                "unrealized_pnl_pct": u_pnl_pct,
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=["yahoo", "quantity", "market_value_gbp", "cost_basis_gbp",
                     "unrealized_pnl_gbp", "unrealized_pnl_pct"]
        )

    return (
        pd.DataFrame(rows)
        .sort_values("market_value_gbp", ascending=False)
        .reset_index(drop=True)
    )


def lifetime_pnl_by_ticker(
    trades: pd.DataFrame, valuation: ValuationResult | None = None
) -> pd.DataFrame:
    """All-time FIFO P&L per fungible ticker: realised + unrealised (open leg).

    * ``realized_gbp`` — locking in sells (including partial exits).
    * ``unrealized_gbp`` — mark-to-last-bar on remaining shares (needs ``valuation``).
    * ``total_gbp`` — ``realized + unrealized``. Excludes dividends/interest booked in cash ledger.

    Unpriced bucket rows (``yahoo=None``) have no mark-to-market; ``unrealized_gbp``
    and ``total_pct`` are NaN and ``total_gbp`` equals realised only.
    """
    states = fifo_states_from_trades(trades)

    last_holdings = pd.Series(dtype=float)
    last_qty = pd.Series(dtype=float)
    if valuation is not None and not valuation.holdings_gbp.empty:
        last_holdings = valuation.holdings_gbp.iloc[-1]
        last_qty = valuation.quantity.iloc[-1]

    rows: list[dict] = []
    for fk, st in states.items():
        yh = st.yahoo
        open_q = st.open_qty
        mv = float(last_holdings[yh]) if yh is not None and yh in last_holdings.index else 0.0

        qty_panel = (
            float(last_qty[yh]) if yh is not None and yh in last_qty.index else float(open_q)
        )
        cost_open = st.cost_basis_open_gbp

        if open_q < 1e-6:
            unrealized = 0.0
            mv_disp = 0.0
        elif yh is None:
            unrealized = float("nan")
            mv_disp = 0.0
        else:
            unrealized = mv - cost_open
            mv_disp = mv

        realized = st.realized_gbp
        total_g = realized if pd.isna(unrealized) else realized + unrealized

        denom = gross_buy_notional_abs_gbp(trades, fk)
        total_pct = total_g / denom if denom else float("nan")

        y_disp = yh if yh else "(unpriced)"

        rows.append(
            {
                "yahoo": y_disp,
                "yahoo_raw": yh,
                "fifo_key": fk,
                "market_names": "; ".join(sorted(st.market_names)),
                "fills": st.fill_count,
                "total_buy_qty": st.total_buy_qty,
                "total_sell_qty": st.total_sell_qty,
                "open_qty": qty_panel if open_q >= 1e-6 else 0.0,
                "realized_gbp": realized,
                "market_value_gbp": mv_disp,
                "cost_basis_open_gbp": cost_open if open_q >= 1e-6 else 0.0,
                "unrealized_gbp": unrealized,
                "total_gbp": total_g,
                "total_pct": total_pct,
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=[
                "yahoo",
                "market_names",
                "open_qty",
                "realized_gbp",
                "market_value_gbp",
                "unrealized_gbp",
                "total_gbp",
                "total_pct",
            ]
        )

    df = pd.DataFrame(rows)
    df = df.assign(_abs_total=df["total_gbp"].abs()).sort_values(
        "_abs_total", ascending=False
    ).drop(columns="_abs_total").reset_index(drop=True)
    return df


def portfolio_returns(
    transactions: pd.DataFrame,
    trades: pd.DataFrame,
    valuation: ValuationResult,
) -> PortfolioReturns:
    """Headline portfolio P&L figures."""
    cf = cashflow_summary(transactions)
    deposits_in = cf.net_deposits
    current_value = float(valuation.total_gbp.iloc[-1])
    total_pnl = current_value - deposits_in
    pct = (total_pnl / deposits_in) if deposits_in else float("nan")

    realized = sum(st.realized_gbp for st in fifo_states_from_trades(trades).values())
    u_df = unrealized_pnl_per_ticker(trades, valuation)
    unrealized = float(u_df["unrealized_pnl_gbp"].sum()) if not u_df.empty else 0.0

    return PortfolioReturns(
        deposits_in=deposits_in,
        current_value=current_value,
        total_pnl=total_pnl,
        total_pnl_pct=pct,
        realized_pnl_gbp=realized,
        unrealized_pnl_gbp=unrealized,
    )
