"""Top-level summary metrics derived from the parsed CSVs + valuation."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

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

    deposits_in: float            # net new money put in (deposits - withdrawals)
    current_value: float          # today's total account value in GBP
    total_pnl: float              # current_value - deposits_in
    total_pnl_pct: float          # total_pnl / deposits_in
    realized_pnl_gbp: float       # sum of trade.cost_proceeds_gbp for closed positions
    unrealized_pnl_gbp: float     # current holdings value - cost basis of remaining shares


def realized_pnl_per_ticker(trades: pd.DataFrame) -> pd.DataFrame:
    """Per-ticker realized P&L (GBP) using FIFO matching.

    Uses `cost_proceeds_gbp` from each trade fill; sells contribute proceeds,
    buys contribute negative cost. Only fully or partially closed positions
    contribute to realized P&L; unrealized portion is handled separately.

    Returns DataFrame [market_name, total_realized_gbp, fills, total_buy_qty, total_sell_qty].
    """
    if trades.empty:
        return pd.DataFrame(
            columns=["market_name", "total_realized_gbp", "fills", "total_buy_qty", "total_sell_qty"]
        )

    out_rows = []
    for market, group in trades.sort_values("timestamp").groupby("market_name"):
        # FIFO lot tracking: list of [qty_remaining, gbp_cost_per_share]
        lots: list[list[float]] = []
        realized = 0.0
        total_buy = 0
        total_sell = 0
        for _, t in group.iterrows():
            qty = int(t["quantity"])
            gbp = float(t["cost_proceeds_gbp"])
            if qty > 0:
                # buy: cost is negative; gbp_per_share = -gbp/qty
                lots.append([float(qty), -gbp / qty])
                total_buy += qty
            elif qty < 0:
                # sell: proceeds positive; sell against the front of FIFO lots
                remaining = -qty
                proceeds_per_share = gbp / remaining if remaining else 0.0
                while remaining > 0 and lots:
                    lot_qty, lot_cost = lots[0]
                    take = min(lot_qty, remaining)
                    realized += take * (proceeds_per_share - lot_cost)
                    lot_qty -= take
                    remaining -= take
                    if lot_qty <= 1e-9:
                        lots.pop(0)
                    else:
                        lots[0][0] = lot_qty
                if remaining > 0:
                    # short sale (no prior lot); treat realized as the proceeds with zero basis.
                    realized += remaining * proceeds_per_share
                total_sell += -qty
        out_rows.append(
            {
                "market_name": market,
                "total_realized_gbp": realized,
                "fills": len(group),
                "total_buy_qty": total_buy,
                "total_sell_qty": total_sell,
            }
        )
    return (
        pd.DataFrame(out_rows)
        .sort_values("total_realized_gbp", ascending=False)
        .reset_index(drop=True)
    )


def unrealized_pnl_per_ticker(
    trades: pd.DataFrame, valuation: ValuationResult
) -> pd.DataFrame:
    """Per-ticker unrealized P&L = current GBP value - GBP cost of remaining shares.

    Cost basis of remaining shares is computed FIFO. Returns DataFrame indexed
    by yahoo ticker with columns [quantity, market_value_gbp, cost_basis_gbp,
    unrealized_pnl_gbp, unrealized_pnl_pct].
    """
    if trades.empty or valuation.quantity.empty:
        return pd.DataFrame(
            columns=["yahoo", "quantity", "market_value_gbp", "cost_basis_gbp",
                     "unrealized_pnl_gbp", "unrealized_pnl_pct"]
        )

    # Resolve trades to yahoo tickers
    from ig_analytics.portfolio.symbols import resolve as resolve_symbol

    rows = []
    last_holdings = valuation.holdings_gbp.iloc[-1]
    last_qty = valuation.quantity.iloc[-1]

    yahoo_per_market = {m: resolve_symbol(m).yahoo for m in trades["market_name"].unique()}
    trades_by_yahoo = trades.assign(
        yahoo=trades["market_name"].map(yahoo_per_market)
    )

    for ticker, group in trades_by_yahoo.dropna(subset=["yahoo"]).groupby("yahoo"):
        lots: list[list[float]] = []
        for _, t in group.sort_values("timestamp").iterrows():
            qty = int(t["quantity"])
            gbp = float(t["cost_proceeds_gbp"])
            if qty > 0:
                lots.append([float(qty), -gbp / qty])
            elif qty < 0:
                remaining = -qty
                while remaining > 0 and lots:
                    lot_qty, _ = lots[0]
                    take = min(lot_qty, remaining)
                    lot_qty -= take
                    remaining -= take
                    if lot_qty <= 1e-9:
                        lots.pop(0)
                    else:
                        lots[0][0] = lot_qty

        remaining_qty = sum(q for q, _ in lots)
        cost_basis = sum(q * c for q, c in lots)
        if remaining_qty <= 0:
            continue
        market_value = float(last_holdings.get(ticker, 0.0))
        u_pnl = market_value - cost_basis
        u_pnl_pct = (u_pnl / cost_basis) if cost_basis else float("nan")
        rows.append(
            {
                "yahoo": ticker,
                "quantity": float(last_qty.get(ticker, 0)),
                "market_value_gbp": market_value,
                "cost_basis_gbp": cost_basis,
                "unrealized_pnl_gbp": u_pnl,
                "unrealized_pnl_pct": u_pnl_pct,
            }
        )

    return (
        pd.DataFrame(rows)
        .sort_values("market_value_gbp", ascending=False)
        .reset_index(drop=True)
    )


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

    realized = float(realized_pnl_per_ticker(trades)["total_realized_gbp"].sum())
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
