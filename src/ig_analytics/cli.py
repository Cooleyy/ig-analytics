"""Typer CLI for ig-analytics.

Available commands:
    summary         - print headline metrics + top holdings
    refresh-prices  - pre-warm the price cache for current holdings
    charts          - write all Plotly HTML charts (archives prior *.html under old/)
    account-chart   - render the account value HTML chart
    holdings-chart  - render the current holdings treemap
    pnl-chart       - render the lifetime FIFO P&L bar chart (with total row)
    account-vs-cspx-chart - IG vs passive CSPX.L value over time
    benchmark-chart      - CSPX.L + VUKE passive curves + IG comparison HTML
    cashflow-chart  - render the monthly cashflow chart
    dashboard       - launch the Streamlit dashboard
"""
from __future__ import annotations

import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

from ig_analytics import config
from ig_analytics.analysis.benchmark import (
    BenchmarkCompareResult,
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
    cashflow_chart,
    holdings_over_time_chart,
    holdings_treemap,
    lifetime_pnl_bar_chart,
)
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.symbols import resolve as resolve_symbol
from ig_analytics.portfolio.valuation import value_over_time
from ig_analytics.prices.cached import CachedPriceProvider
from ig_analytics.prices.yfinance_provider import YFinanceProvider

app = typer.Typer(help="Analyse IG.com share-dealing CSV exports.")
console = Console()


def _load() -> tuple:
    """Parse both CSVs and run the daily valuation."""
    tx = parse_transactions()
    tr = parse_trades()
    val = value_over_time(tx, tr, freq="1d")
    return tx, tr, val


@app.command()
def summary() -> None:
    """Print headline metrics + top holdings."""
    tx, tr, val = _load()

    cf = cashflow_summary(tx)
    ret = portfolio_returns(tx, tr, val)

    console.rule("[bold]Account summary[/bold]")
    table = Table(show_header=False, box=None, padding=(0, 1))
    table.add_column("metric", style="dim")
    table.add_column("value", justify="right")
    table.add_row("Current value (today)", f"£{ret.current_value:,.2f}")
    table.add_row("Net deposits", f"£{ret.deposits_in:,.2f}")
    table.add_row("Total P&L", f"£{ret.total_pnl:,.2f} ({ret.total_pnl_pct:+.1%})")
    table.add_row("  Realized", f"£{ret.realized_pnl_gbp:,.2f}")
    table.add_row("  Unrealized", f"£{ret.unrealized_pnl_gbp:,.2f}")
    table.add_row("Dividends collected", f"£{cf.dividends:,.2f}")
    table.add_row("Interest collected", f"£{cf.interest:,.2f}")
    table.add_row("Commissions paid", f"£{-cf.commissions:,.2f}")
    table.add_row("Taxes (SDRT/PTM/Sec31)", f"£{-cf.taxes:,.2f}")
    table.add_row("Custody fees", f"£{-cf.custody_fees:,.2f}")
    console.print(table)

    holdings = unrealized_pnl_per_ticker(tr, val)
    if not holdings.empty:
        console.rule("[bold]Current holdings[/bold]")
        htbl = Table()
        htbl.add_column("ticker")
        htbl.add_column("qty", justify="right")
        htbl.add_column("market value", justify="right")
        htbl.add_column("cost basis", justify="right")
        htbl.add_column("unrealized P&L", justify="right")
        for _, row in holdings.iterrows():
            pnl_str = f"£{row.unrealized_pnl_gbp:,.0f} ({row.unrealized_pnl_pct:+.1%})"
            style = "green" if row.unrealized_pnl_gbp >= 0 else "red"
            htbl.add_row(
                row.yahoo,
                f"{row.quantity:,.0f}",
                f"£{row.market_value_gbp:,.0f}",
                f"£{row.cost_basis_gbp:,.0f}",
                f"[{style}]{pnl_str}[/{style}]",
            )
        console.print(htbl)

    console.rule("[bold]Lifetime P&L by instrument (FIFO, GBP)[/bold]")
    console.print(
        "[dim]Realised adds up partial exits; unrealised marks the open leg. "
        "Dividends/interest excluded (see Cash flow tab). Sorted by magnitude of total. "
        "(unpriced) = no Yahoo ticker (often rights placeholders); unrealised shown as dash.[/dim]"
    )
    life = lifetime_pnl_by_ticker(tr, val)

    def _ellipsis(s: str, width: int = 44) -> str:
        s = str(s).replace("\n", " ")
        return s if len(s) <= width else s[: width - 1] + "…"

    if life.empty:
        console.print("[dim](no fills in trade history)[/dim]")
    else:
        lt = Table(show_lines=False)
        lt.add_column("ticker")
        lt.add_column("IG name(s)")
        lt.add_column("open", justify="right")
        lt.add_column("realised", justify="right")
        lt.add_column("unreal.", justify="right")
        lt.add_column("total", justify="right")
        lt.add_column("total %", justify="right")
        for _, row in life.iterrows():
            tt = row["total_gbp"]
            sty = "green" if tt >= 0 else "red"
            pct = row["total_pct"]
            pct_s = "" if pd.isna(pct) else f"{pct:+.1%}"
            u_raw = row["unrealized_gbp"]
            u_str = "—" if pd.isna(u_raw) else f"£{u_raw:,.0f}"
            lt.add_row(
                str(row["yahoo"]),
                _ellipsis(row["market_names"]),
                f"{row['open_qty']:,.0f}",
                f"£{row['realized_gbp']:,.0f}",
                u_str,
                f"[{sty}]£{row['total_gbp']:,.0f}[/{sty}]",
                pct_s,
            )
        sum_r = float(life["realized_gbp"].sum())
        sum_g = float(life["total_gbp"].sum())
        u_series = life["unrealized_gbp"]
        u_sum_s = (
            "—"
            if not u_series.notna().any()
            else f"£{float(u_series.sum(skipna=True)):,.0f}"
        )
        agg_sty = "green" if sum_g >= 0 else "red"
        lt.add_section()
        lt.add_row(
            "[bold]TOTAL[/bold]",
            "",
            "",
            f"[bold]£{sum_r:,.0f}[/bold]",
            u_sum_s,
            f"[bold {agg_sty}]£{sum_g:,.0f}[/bold {agg_sty}]",
            "",
        )
        console.print(lt)

    console.rule("[bold]Passive benchmarks (deposit/withdraw only)[/bold]")
    console.print(
        "[dim]Hypothetical **CSPX.L** (S&P 500 UCITS) and **VUKE.L** sleeves from transaction **cash_in** / "
        "**cash_out**; same-day GBP closes (USD via GBPUSD=X). Trade rows excluded.[/dim]"
    )
    spx_bm, ftse_bm = benchmark_compare_both(transactions=tx, valuation=val)
    ig_latest = float(spx_bm.actual_total_gbp.iloc[-1])
    console.print(f"[dim]Your IG total (today):[/dim] [bold]£{ig_latest:,.0f}[/bold]")
    bmt = Table()
    bmt.add_column("Benchmark")
    bmt.add_column("Latest passive GBP", justify="right")
    bmt.add_column("Excess (IG - passive)", justify="right")

    def _bench_row(cm: BenchmarkCompareResult) -> None:
        pv = float(cm.benchmark_total_gbp.iloc[-1])
        ex = float(cm.excess_gbp.iloc[-1])
        sty = "green" if ex >= 0 else "red"
        bmt.add_row(
            f"{benchmark_label_short(cm.benchmark_key)} [{cm.ticker}]",
            f"£{pv:,.0f}",
            f"[{sty}]£{ex:,.0f}[/{sty}]",
        )

    _bench_row(spx_bm)
    _bench_row(ftse_bm)
    console.print(bmt)

    tranches = cash_deposit_tranche_table(transactions=tx, valuation=val)
    if not tranches.empty:
        console.rule("[bold]Cash deposits: CSPX.L spot to latest close[/bold]")
        console.print(
            "[dim]Each **cash_in** GBP tranche at CSPX close that day x price today "
            "(USD CSPX converts via GBPUSD=X). "
            "Same % for two deposits on the same day. Funding rows only.[/dim]"
        )

        def _trunc(s: str, w: int = 32) -> str:
            s = str(s).replace("\n", " ")
            return s if len(s) <= w else s[: w - 1] + "…"

        tt = Table(show_lines=False)
        tt.add_column("Deposited (UTC)")
        tt.add_column("summary")
        tt.add_column("£ in", justify="right")
        tt.add_column("CSPX now", justify="right")
        tt.add_column("CSPX %", justify="right")
        for _, z in tranches.iterrows():
            ds = z["deposit_utc"]
            ts_s = ds.strftime("%Y-%m-%d %H:%M") if hasattr(ds, "strftime") else str(ds)[:16]
            sp = z["cspx_gain_pct"]
            sp_s = "" if pd.isna(sp) else f"{sp:+.1%}"
            sn_cspx = z["cspx_now_gbp"]
            tt.add_row(
                ts_s,
                _trunc(z["summary"], 28),
                f"£{z['deposit_gbp']:,.0f}",
                "—" if pd.isna(sn_cspx) else f"£{sn_cspx:,.0f}",
                sp_s,
            )
        console.print(tt)


@app.command("refresh-prices")
def refresh_prices(
    days: int = typer.Option(60, help="Window to refresh (days back from today)"),
) -> None:
    """Pre-warm the price cache for tickers currently held."""
    tx, tr, val = _load()
    end = datetime.now(UTC)
    start = end - timedelta(days=days)
    provider = CachedPriceProvider(YFinanceProvider())

    needed = sorted({sym.yahoo for sym in (resolve_symbol(m) for m in tr["market_name"].unique()) if sym.yahoo})
    console.print(f"Refreshing {len(needed)} tickers, daily, last {days} days...")
    for ticker in needed:
        df = provider.get_history(ticker, start, end, freq="1d")
        last_close = df["close"].iloc[-1] if not df.empty else float("nan")
        console.print(f"  {ticker:<10} {len(df):>4} bars  last={last_close:,.4f}")


def _save_html(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(path), include_plotlyjs="cdn")
    return path


def _archive_prior_chart_html(output_dir: Path) -> Path | None:
    """Move every *.html sitting directly under output_dir into old/<timestamp>.

    Leaves subfolders alone (except that archived files land under output_dir/old).
    This clears stale names from older CLI defaults (holdings.html, etc.) so only
    the freshly written bundle files remain at the top level.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    prior = sorted(output_dir.glob("*.html"))
    if not prior:
        return None
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")
    dest_dir = output_dir / "old" / stamp
    dest_dir.mkdir(parents=True, exist_ok=False)
    for src in prior:
        shutil.move(str(src), str(dest_dir / src.name))
    return dest_dir


@app.command("charts")
def charts_bundle(
    out: Path = typer.Option(
        Path("charts"),
        "--out",
        "-o",
        help="Directory to write HTML files into (created if missing)",
    ),
    include_holdings_area: bool = typer.Option(
        True,
        "--holdings-area/--no-holdings-area",
        help="Also write holdings_stacked.html (stacked area over time)",
    ),
    archive: bool = typer.Option(
        True,
        "--archive/--no-archive",
        help="Before writing, move existing top-level *.html here to old/<timestamp>/",
    ),
) -> None:
    """Write every chart as HTML: account value, IG vs CSPX, holdings, P&L, benchmark, cashflow.

    Parses CSVs and runs valuation once, then builds all figures — faster than
    calling each *-chart command separately.

    By default any *.html already in --out is moved under old/<utc-timestamp>/ so the
    only files at the chart root are the new run (avoids orphaned older filenames).
    """
    out = out.resolve()
    if archive:
        moved_to = _archive_prior_chart_html(out)
        if moved_to:
            n = len(list(moved_to.iterdir()))
            console.print(f"Archived [bold]{n}[/bold] prior HTML file(s) → [bold]{moved_to}[/bold]")
    tx, tr, val = _load()
    written: list[Path] = []
    written.append(_save_html(account_value_chart(val, transactions=tx), out / "account_value.html"))
    written.append(
        _save_html(account_value_vs_cspx_benchmark_chart(val, tx), out / "account_vs_cspx.html")
    )
    written.append(_save_html(holdings_treemap(val), out / "holdings_treemap.html"))
    if include_holdings_area:
        written.append(_save_html(holdings_over_time_chart(val), out / "holdings_stacked.html"))
    written.append(_save_html(lifetime_pnl_bar_chart(tr, val), out / "pnl.html"))
    written.append(_save_html(benchmark_both_indices_chart(tx, val), out / "benchmark.html"))
    written.append(_save_html(cashflow_chart(tx), out / "cashflow.html"))
    console.print(f"Wrote [bold]{len(written)}[/bold] files under [bold]{out}[/bold]:")
    for p in written:
        console.print(f"  {p}")


@app.command("account-chart")
def account_chart(
    output: Path = typer.Option(Path("account_value.html"), help="Output HTML path"),
) -> None:
    """Build the account-value-over-time chart."""
    tx, tr, val = _load()
    fig = account_value_chart(val, transactions=tx)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command("holdings-chart")
def holdings_chart(
    output: Path = typer.Option(Path("holdings.html"), help="Output HTML path"),
    over_time: bool = typer.Option(False, help="Show stacked area over time instead of treemap"),
) -> None:
    """Build the current-holdings chart."""
    tx, tr, val = _load()
    fig = holdings_over_time_chart(val) if over_time else holdings_treemap(val)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command("pnl-chart")
def pnl_chart(
    output: Path = typer.Option(Path("pnl.html"), help="Output HTML path"),
) -> None:
    """Build the lifetime FIFO P&L chart (per ticker plus total roll-up row)."""
    tx, tr, val = _load()
    fig = lifetime_pnl_bar_chart(tr, val)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command("account-vs-cspx-chart")
def account_vs_cspx_chart_cmd(
    output: Path = typer.Option(Path("account_vs_cspx.html"), help="Output HTML path"),
) -> None:
    """Build IG total value vs passive CSPX.L (external cash-flow buy-and-hold)."""
    tx, tr, val = _load()
    fig = account_value_vs_cspx_benchmark_chart(val, tx)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command("benchmark-chart")
def benchmark_chart(
    output: Path = typer.Option(Path("benchmark.html"), help="Output HTML path"),
) -> None:
    """Build IG vs passive CSPX.L (S&P 500 UCITS) and VUKE.L (deposit/withdraw buy-and-hold)."""
    tx, tr, val = _load()
    fig = benchmark_both_indices_chart(tx, val)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command("cashflow-chart")
def cashflow_chart_cmd(
    output: Path = typer.Option(Path("cashflow.html"), help="Output HTML path"),
) -> None:
    """Build the monthly cashflow chart."""
    tx, _, _ = _load()
    fig = cashflow_chart(tx)
    out = _save_html(fig, output)
    console.print(f"Wrote [bold]{out.resolve()}[/bold]")


@app.command()
def dashboard() -> None:
    """Launch the Streamlit dashboard in a new browser tab."""
    app_path = Path(__file__).parent / "streamlit_app.py"
    cmd = ["streamlit", "run", str(app_path)]
    console.print(f"Launching: [bold]{' '.join(cmd)}[/bold]")
    subprocess.run(cmd, check=False, cwd=config.REPO_ROOT)


if __name__ == "__main__":
    app()
