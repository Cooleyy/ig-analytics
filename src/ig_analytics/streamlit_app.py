"""Streamlit dashboard for ig-analytics.

Tabs: Overview, Benchmark (passive ETF vs IG), Holdings, FIFO lifetime totals, cash flow,
trade fills.

Launch via `uv run streamlit run src/ig_analytics/streamlit_app.py`
or via the CLI: `uv run ig-analytics dashboard`.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import streamlit as st

from ig_analytics.analysis.benchmark import (
    benchmark_compare,
    benchmark_compare_both,
    benchmark_label_short,
    cash_deposit_tranche_table,
)
from ig_analytics.analysis.metrics import (
    cashflow_summary,
    lifetime_pnl_by_ticker,
    portfolio_returns,
    unrealized_pnl_per_ticker,
)
from ig_analytics.charts.builders import (
    account_value_chart,
    account_value_vs_cspx_benchmark_chart,
    benchmark_both_indices_chart,
    benchmark_vs_index_chart,
    cashflow_chart,
    holdings_over_time_chart,
    holdings_treemap,
    lifetime_pnl_bar_chart,
)
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.valuation import value_over_time

st.set_page_config(
    page_title="IG Analytics",
    page_icon=":chart_with_upwards_trend:",
    layout="wide",
)


@st.cache_data(show_spinner="Parsing CSVs and fetching prices...")
def _load(end_iso: str) -> dict:
    tx = parse_transactions()
    tr = parse_trades()
    val = value_over_time(tx, tr, freq="1d", end=datetime.fromisoformat(end_iso))
    return {"tx": tx, "tr": tr, "val": val}


def _money(v: float) -> str:
    return f"£{v:,.2f}"


def _bench_radio_label(key: str) -> str:
    if key == "BOTH":
        return "Both (CSPX.L + VUKE.L)"
    return benchmark_label_short(key)


end = datetime.now(UTC).replace(microsecond=0)
state = _load(end.isoformat())
tx: pd.DataFrame = state["tx"]
tr: pd.DataFrame = state["tr"]
val = state["val"]

cf = cashflow_summary(tx)
ret = portfolio_returns(tx, tr, val)

st.title("IG Analytics")
st.caption(
    f"CSV range: {tx['timestamp'].min():%Y-%m-%d} to {tx['timestamp'].max():%Y-%m-%d}  ·  "
    f"Price grid through {val.grid[-1]:%Y-%m-%d}"
)

m1, m2, m3, m4 = st.columns(4)
m1.metric("Account value", _money(ret.current_value))
m2.metric("Net deposits", _money(ret.deposits_in))
m3.metric(
    "Total P&L",
    _money(ret.total_pnl),
    f"{ret.total_pnl_pct:+.1%}",
)
m4.metric("Dividends collected", _money(cf.dividends))

tab_overview, tab_bench, tab_holdings, tab_pnl, tab_cash, tab_trades = st.tabs(
    ["Overview", "Benchmark", "Holdings", "P&L", "Cash flow", "Trade log"]
)

with tab_overview:
    st.plotly_chart(account_value_chart(val, transactions=tx), use_container_width=True)
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Lifetime totals")
        summary_df = pd.DataFrame(
            {
                "Metric": [
                    "Deposits",
                    "Withdrawals",
                    "Net deposits",
                    "Dividends",
                    "Interest",
                    "Commissions",
                    "Taxes",
                    "Custody fees",
                    "Realized P&L",
                    "Unrealized P&L",
                ],
                "Amount (GBP)": [
                    cf.deposits,
                    cf.withdrawals,
                    cf.net_deposits,
                    cf.dividends,
                    cf.interest,
                    cf.commissions,
                    cf.taxes,
                    cf.custody_fees,
                    ret.realized_pnl_gbp,
                    ret.unrealized_pnl_gbp,
                ],
            }
        )
        st.dataframe(
            summary_df.style.format({"Amount (GBP)": "£{:,.2f}"}),
            use_container_width=True,
            hide_index=True,
        )
    with c2:
        st.subheader("Last 30 days of value changes")
        recent = val.total_gbp.iloc[-30:]
        delta = recent.iloc[-1] - recent.iloc[0]
        st.metric("30-day change", _money(delta), f"{delta / recent.iloc[0]:+.1%}")
        st.line_chart(recent)

with tab_bench:
    st.subheader("IG account vs passive CSPX.L (over time)")
    st.plotly_chart(
        account_value_vs_cspx_benchmark_chart(val, tx), use_container_width=True
    )
    st.markdown("---")
    st.subheader("Benchmark detail (charts & tables)")
    bench_key = st.radio(
        "Hypothetical ETF (cash_in / cash_out only)",
        options=("SPX", "FTSE100", "BOTH"),
        format_func=_bench_radio_label,
        horizontal=True,
    )
    if bench_key == "BOTH":
        bm_pair = benchmark_compare_both(transactions=tx, valuation=val)
        bm_spx, bm_ftse = bm_pair
        st.plotly_chart(
            benchmark_both_indices_chart(tx, val, pair=bm_pair),
            use_container_width=True,
        )
        b1, b2, b3 = st.columns(3)
        b1.metric("Latest account", _money(float(bm_spx.actual_total_gbp.iloc[-1])))
        b2.metric("Passive CSPX.L (latest)", _money(float(bm_spx.benchmark_total_gbp.iloc[-1])))
        b3.metric("Passive VUKE.L (latest)", _money(float(bm_ftse.benchmark_total_gbp.iloc[-1])))
        st.caption(
            f"Excess vs CSPX.L: {_money(float(bm_spx.excess_gbp.iloc[-1]))} · "
            f"vs VUKE.L: {_money(float(bm_ftse.excess_gbp.iloc[-1]))}"
        )
    else:
        assert bench_key in ("SPX", "FTSE100")
        bm = benchmark_compare(transactions=tx, valuation=val, benchmark_key=bench_key)
        st.plotly_chart(benchmark_vs_index_chart(bm), use_container_width=True)
        b1, b2, b3 = st.columns(3)
        b1.metric("Latest account", _money(float(bm.actual_total_gbp.iloc[-1])))
        b2.metric(f"Latest passive {bm.ticker}", _money(float(bm.benchmark_total_gbp.iloc[-1])))
        b3.metric("Excess vs benchmark", _money(float(bm.excess_gbp.iloc[-1])))
    st.caption(
        "Method: IG cash_in/cash_out only; hypothetical CSPX.L (USD) converts via GBPUSD=X; "
        "VUKE.L in GBP terms. ETF daily closes. "
        "Share dealing settlements, IG dividends, fees and tax lines excluded from passive tracks."
    )
    tr_tab = cash_deposit_tranche_table(transactions=tx, valuation=val)
    if not tr_tab.empty:
        st.subheader("Each cash deposit — value today if parked in CSPX.L at that day")
        st.caption(
            "Formula: deposit x (latest ETF GBP price / price on deposit day). "
            "All deposits that share the same calendar day get the same % return."
        )
        display = tr_tab.rename(
            columns={
                "deposit_utc": "When (UTC)",
                "summary": "IG summary",
                "deposit_gbp": "Deposited",
                "cspx_now_gbp": "CSPX.L now",
                "cspx_gain_gbp": "CSPX.L gain",
                "cspx_gain_pct": "CSPX.L return",
            }
        )
        st.dataframe(
            display.style.format(
                {
                    "Deposited": "£{:,.2f}",
                    "CSPX.L now": "£{:,.2f}",
                    "CSPX.L gain": "£{:,.2f}",
                    "CSPX.L return": "{:+.1%}",
                },
                na_rep="—",
            ),
            use_container_width=True,
            hide_index=True,
        )

with tab_holdings:
    st.plotly_chart(holdings_treemap(val), use_container_width=True)
    st.plotly_chart(holdings_over_time_chart(val), use_container_width=True)
    st.subheader("Holdings detail")
    h_df = unrealized_pnl_per_ticker(tr, val)
    st.dataframe(
        h_df.style.format(
            {
                "quantity": "{:,.0f}",
                "market_value_gbp": "£{:,.2f}",
                "cost_basis_gbp": "£{:,.2f}",
                "unrealized_pnl_gbp": "£{:,.2f}",
                "unrealized_pnl_pct": "{:+.1%}",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

with tab_pnl:
    st.plotly_chart(lifetime_pnl_bar_chart(tr, val), use_container_width=True)
    st.subheader("Lifetime P&L (FIFO, GBP — all instruments)")
    st.caption(
        "Realised includes gains/losses on partial exits. Unrealised marks the remaining "
        "book. Dividends and interest appear under Cash flow, not here. "
        "**(unpriced)** rows have no Yahoo symbol (often rights lines); unrealised cannot be valued here."
    )
    life = lifetime_pnl_by_ticker(tr, val)
    life_display = life[
        [
            "yahoo",
            "market_names",
            "fills",
            "total_buy_qty",
            "total_sell_qty",
            "open_qty",
            "realized_gbp",
            "cost_basis_open_gbp",
            "market_value_gbp",
            "unrealized_gbp",
            "total_gbp",
            "total_pct",
        ]
    ]
    st.dataframe(
        life_display.style.format(
            {
                "open_qty": "{:,.0f}",
                "realized_gbp": "£{:,.2f}",
                "cost_basis_open_gbp": "£{:,.2f}",
                "market_value_gbp": "£{:,.2f}",
                "unrealized_gbp": "£{:,.2f}",
                "total_gbp": "£{:,.2f}",
                "total_pct": "{:+.1%}",
            },
            na_rep="—",
        ),
        use_container_width=True,
        hide_index=True,
    )

with tab_cash:
    st.plotly_chart(cashflow_chart(tx), use_container_width=True)
    st.subheader("Cash events")
    st.dataframe(
        tx[["timestamp", "category", "amount_gbp", "summary", "market_name"]],
        use_container_width=True,
        hide_index=True,
    )

with tab_trades:
    st.subheader("Trade fills")
    cols = [
        "timestamp",
        "market_name",
        "direction",
        "quantity",
        "price_native",
        "currency",
        "cost_proceeds_gbp",
        "conversion_rate",
    ]
    st.dataframe(tr[cols], use_container_width=True, hide_index=True)
