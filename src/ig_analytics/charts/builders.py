"""Plotly chart builders.

Each function returns a `plotly.graph_objects.Figure`. The CLI / Streamlit
layers decide whether to write to HTML or render in-place.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from ig_analytics.analysis.benchmark import (
    BenchmarkCompareResult,
    benchmark_compare,
    benchmark_compare_both,
    benchmark_label_short,
)
from ig_analytics.analysis.metrics import lifetime_pnl_by_ticker, unrealized_pnl_per_ticker
from ig_analytics.portfolio.cash_ledger import build_cash_ledger
from ig_analytics.portfolio.valuation import ValuationResult

_PLOTLY_TEMPLATE = "plotly_white"
_GBP = "£"


def _format_gbp(v: float) -> str:
    return f"{_GBP}{v:,.2f}"


def account_value_chart(
    valuation: ValuationResult, transactions: pd.DataFrame | None = None
) -> go.Figure:
    """Total account value over time, with cash & holdings stacked."""
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=valuation.cash_gbp.index,
            y=valuation.cash_gbp.values,
            name="Cash",
            mode="lines",
            line={"width": 0.5, "color": "#9CA3AF"},
            stackgroup="one",
            hovertemplate="<b>Cash</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    holdings_total = valuation.holdings_gbp.sum(axis=1)
    fig.add_trace(
        go.Scatter(
            x=holdings_total.index,
            y=holdings_total.values,
            name="Holdings",
            mode="lines",
            line={"width": 0.5, "color": "#3B82F6"},
            stackgroup="one",
            hovertemplate="<b>Holdings</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=valuation.total_gbp.index,
            y=valuation.total_gbp.values,
            name="Total value",
            mode="lines",
            line={"width": 2, "color": "#111827"},
            hovertemplate="<b>Total</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )

    # Optional cumulative net deposits line for "money in" reference
    if transactions is not None and not transactions.empty:
        cash = build_cash_ledger(
            transactions[transactions["category"].isin(["cash_in", "cash_out"])]
        )
        if not cash.empty:
            cum = cash[["timestamp", "balance_gbp"]].rename(columns={"balance_gbp": "deposits"})
            fig.add_trace(
                go.Scatter(
                    x=cum["timestamp"],
                    y=cum["deposits"],
                    name="Net deposits",
                    mode="lines",
                    line={"width": 2, "color": "#DC2626", "dash": "dot"},
                    hovertemplate="<b>Net deposits</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
                )
            )

    fig.update_layout(
        title="Account value over time",
        xaxis_title="Date",
        yaxis_title="Value (GBP)",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.15},
    )
    return fig


def account_value_vs_cspx_benchmark_chart(
    valuation: ValuationResult,
    transactions: pd.DataFrame,
) -> go.Figure:
    """Actual IG total value vs hypothetical **CSPX.L** sleeve (same cash-in/out rule as benchmarks)."""
    bm = benchmark_compare(
        transactions=transactions,
        valuation=valuation,
        benchmark_key="SPX",
    )
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=valuation.grid,
            y=valuation.total_gbp.values,
            name="Your IG account",
            mode="lines",
            line={"width": 2.2, "color": "#111827"},
            hovertemplate="<b>IG total</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=bm.grid,
            y=bm.benchmark_total_gbp.values,
            name=f"Passive {bm.ticker} (external cash flows)",
            mode="lines",
            line={"width": 2, "color": "#16A34A", "dash": "dot"},
            hovertemplate="<b>CSPX.L buy & hold</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Account value vs passive {bm.ticker} (deposit/withdraw model)",
        xaxis_title="Date",
        yaxis_title="Total value (GBP)",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.22},
    )
    return fig


def holdings_treemap(valuation: ValuationResult) -> go.Figure:
    """Today's holdings as a treemap, sized by GBP value."""
    last = valuation.holdings_gbp.iloc[-1]
    last = last[last.abs() > 1.0].sort_values(ascending=False)
    if last.empty:
        return go.Figure().update_layout(title="No holdings to display", template=_PLOTLY_TEMPLATE)

    fig = go.Figure(
        go.Treemap(
            labels=last.index,
            parents=[""] * len(last),
            values=last.values,
            textinfo="label+value+percent root",
            texttemplate="<b>%{label}</b><br>£%{value:,.0f}<br>%{percentRoot}",
            hovertemplate="<b>%{label}</b><br>£%{value:,.2f} (%{percentRoot})<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Current holdings (total: {_format_gbp(float(last.sum()))})",
        template=_PLOTLY_TEMPLATE,
    )
    return fig


def holdings_over_time_chart(valuation: ValuationResult) -> go.Figure:
    """Stacked area chart of per-ticker holdings GBP value over time."""
    holdings = valuation.holdings_gbp.copy()
    keep = holdings.abs().max() > 100.0
    holdings = holdings.loc[:, keep]
    if holdings.empty:
        return go.Figure().update_layout(title="No holdings to display", template=_PLOTLY_TEMPLATE)
    # Order columns by today's GBP value (largest first) so the stacked area
    # paints the biggest holdings on the bottom.
    sort_order = holdings.iloc[-1].abs().sort_values(ascending=False).index
    holdings = holdings.reindex(columns=sort_order)

    fig = go.Figure()
    for col in holdings.columns:
        fig.add_trace(
            go.Scatter(
                x=holdings.index,
                y=holdings[col].values,
                name=col,
                mode="lines",
                line={"width": 0.5},
                stackgroup="one",
                hovertemplate=f"<b>{col}</b><br>%{{x|%Y-%m-%d}}: £%{{y:,.2f}}<extra></extra>",
            )
        )
    fig.update_layout(
        title="Holdings GBP value by ticker over time",
        xaxis_title="Date",
        yaxis_title="Value (GBP)",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
    )
    return fig


def pnl_per_ticker_chart(trades: pd.DataFrame, valuation: ValuationResult) -> go.Figure:
    """Bar chart of unrealized P&L (GBP) per current holding."""
    df = unrealized_pnl_per_ticker(trades, valuation)
    if df.empty:
        return go.Figure().update_layout(title="No open positions", template=_PLOTLY_TEMPLATE)
    df = df.sort_values("unrealized_pnl_gbp", ascending=True)
    colors = ["#16A34A" if v >= 0 else "#DC2626" for v in df["unrealized_pnl_gbp"]]
    fig = go.Figure(
        go.Bar(
            x=df["unrealized_pnl_gbp"],
            y=df["yahoo"],
            orientation="h",
            marker={"color": colors},
            text=[
                f"£{v:,.0f}  ({p:+.1%})"
                for v, p in zip(df["unrealized_pnl_gbp"], df["unrealized_pnl_pct"], strict=True)
            ],
            textposition="auto",
            hovertemplate=(
                "<b>%{y}</b><br>"
                "Unrealized P&L: £%{x:,.2f}<br>"
                "Cost basis: £%{customdata[0]:,.2f}<br>"
                "Market value: £%{customdata[1]:,.2f}"
                "<extra></extra>"
            ),
            customdata=df[["cost_basis_gbp", "market_value_gbp"]].values,
        )
    )
    fig.update_layout(
        title="Unrealized P&L by holding",
        xaxis_title="Unrealized P&L (GBP)",
        yaxis_title="Ticker",
        template=_PLOTLY_TEMPLATE,
    )
    return fig


def lifetime_pnl_bar_chart(trades: pd.DataFrame, valuation: ValuationResult) -> go.Figure:
    """Horizontal bars: lifetime FIFO total P&L (GBP) per instrument plus a TOTAL row at bottom.

    Mirrors the Lifetime P&L table: realised + unrealised from shared FIFO logic.
    The bottom bar sums ``total_gbp`` across all instruments (unpriced stubs use
    realised-only totals where unrealised is not defined).
    """
    df = lifetime_pnl_by_ticker(trades, valuation)
    if df.empty:
        return go.Figure().update_layout(title="No trade data", template=_PLOTLY_TEMPLATE)

    plot_df = df.sort_values("total_gbp", ascending=True).reset_index(drop=True)
    grand_total = float(plot_df["total_gbp"].sum())
    realised_sum = float(plot_df["realized_gbp"].sum())
    unreal_sum = plot_df["unrealized_gbp"].sum(skipna=True)
    unreal_sum_s = (
        _format_gbp(unreal_sum) if not pd.isna(unreal_sum) else "—"
    )

    ys = [*plot_df["yahoo"].astype(str).tolist(), "TOTAL"]
    xs = [*plot_df["total_gbp"].astype(float).tolist(), grand_total]
    colors = ["#16A34A" if v >= 0 else "#DC2626" for v in plot_df["total_gbp"]]
    colors.append("#16A34A" if grand_total >= 0 else "#DC2626")

    unreal_disp = [
        (_format_gbp(u) if pd.notna(u) else "—") for u in plot_df["unrealized_gbp"]
    ]

    reals = [*plot_df["realized_gbp"].astype(float).tolist(), realised_sum]

    unreal_disp_extended = [*unreal_disp, unreal_sum_s]

    text = [*[_format_gbp(v) for v in plot_df["total_gbp"]], _format_gbp(grand_total)]

    fig = go.Figure(
        go.Bar(
            x=xs,
            y=ys,
            orientation="h",
            marker={"color": colors},
            text=text,
            textposition="outside",
            cliponaxis=False,
            hovertemplate=(
                "<b>%{y}</b><br>"
                "Lifetime total (FIFO): %{x:,.2f}<br>"
                "Realised: %{customdata[0]:,.2f}<br>"
                "Unrealised: %{customdata[1]}<extra></extra>"
            ),
            customdata=list(zip(reals, unreal_disp_extended, strict=True)),
        )
    )

    fig.update_layout(
        title="Lifetime P&L (FIFO) per instrument (plus total row)",
        xaxis_title="Lifetime total GBP (realised + unrealised)",
        yaxis_title="Ticker",
        template=_PLOTLY_TEMPLATE,
        yaxis={
            "automargin": True,
            "categoryarray": ys,
            "categoryorder": "array",
        },
    )
    return fig


def benchmark_vs_index_chart(result: BenchmarkCompareResult) -> go.Figure:
    """Actual IG valuation vs hypothetical buy-and-hold index ETF driven by deposits/withdrawals."""
    label = benchmark_label_short(result.benchmark_key)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=result.grid,
            y=result.actual_total_gbp.values,
            name="Your IG account",
            mode="lines",
            line={"width": 1.8, "color": "#1e3a8a"},
            hovertemplate="<b>IG account</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=result.grid,
            y=result.benchmark_total_gbp.values,
            name=f"Passive {result.ticker}",
            mode="lines",
            line={"width": 1.4, "color": "#16A34A", "dash": "dot"},
            hovertemplate=(
                f"<b>{result.ticker}</b><br>"
                "%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=result.grid,
            y=result.excess_gbp.values,
            name="Excess (account - benchmark)",
            mode="lines",
            line={"width": 1.0, "color": "#9D174D"},
            hovertemplate="<b>Excess</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Account vs passive {label}",
        xaxis_title="Date",
        yaxis_title="GBP",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.25},
    )
    return fig


def benchmark_both_indices_chart(
    transactions: pd.DataFrame,
    valuation: ValuationResult,
    *,
    pair: tuple[BenchmarkCompareResult, BenchmarkCompareResult] | None = None,
) -> go.Figure:
    """IG account vs passive **CSPX.L** and **VUKE.L** on the same deposit/withdraw rule."""
    spx, ftse = pair or benchmark_compare_both(
        transactions=transactions, valuation=valuation
    )

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=spx.grid,
            y=spx.actual_total_gbp.values,
            name="Your IG account",
            mode="lines",
            line={"width": 1.8, "color": "#1e3a8a"},
            hovertemplate="<b>IG account</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=spx.grid,
            y=spx.benchmark_total_gbp.values,
            name=f"Passive {spx.ticker} (S&P 500, UCITS)",
            mode="lines",
            line={"width": 1.3, "color": "#16A34A", "dash": "dot"},
            hovertemplate=(
                "<b>" + spx.ticker + "</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>"
            ),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=ftse.grid,
            y=ftse.benchmark_total_gbp.values,
            name=f"Passive {ftse.ticker} (FTSE 100 proxy)",
            mode="lines",
            line={"width": 1.3, "color": "#CA8A04", "dash": "dash"},
            hovertemplate=(
                "<b>" + ftse.ticker + "</b><br>%{x|%Y-%m-%d}: £%{y:,.2f}<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        title="Account vs passive CSPX.L and VUKE.L (external cash flows only)",
        xaxis_title="Date",
        yaxis_title="GBP",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.28},
    )
    return fig


def cashflow_chart(transactions: pd.DataFrame) -> go.Figure:
    """Monthly bar chart broken down by category."""
    if transactions.empty:
        return go.Figure().update_layout(title="No cashflow data", template=_PLOTLY_TEMPLATE)

    df = transactions.copy()
    # tz-naive month start; timezone is irrelevant for monthly aggregation
    df["month"] = df["timestamp"].dt.tz_convert("UTC").dt.tz_localize(None).dt.to_period("M").dt.to_timestamp(how="start")
    pivot = (
        df.pivot_table(
            index="month",
            columns="category",
            values="amount_gbp",
            aggfunc="sum",
            fill_value=0.0,
            observed=True,
        )
        .sort_index()
    )

    fig = go.Figure()
    for col in pivot.columns:
        fig.add_trace(
            go.Bar(
                x=pivot.index,
                y=pivot[col].values,
                name=str(col),
                hovertemplate=f"<b>{col}</b><br>%{{x|%b %Y}}: £%{{y:,.2f}}<extra></extra>",
            )
        )
    fig.update_layout(
        title="Monthly cashflow by category",
        xaxis_title="Month",
        yaxis_title="Cashflow (GBP)",
        barmode="relative",
        template=_PLOTLY_TEMPLATE,
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.2},
    )
    return fig
