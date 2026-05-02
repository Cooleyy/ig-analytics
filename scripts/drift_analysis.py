"""Decompose where our valuation drifts from IG's reported figures.

Per-position snapshot from the 02-May-2026 IG screenshot (markets closed):

  Total account value : £166,730.90
  Positions value     : £150,400.78
  Funds (cash)        : £16,330.12
  P/L                 : £54,148.34

The per-position values below are taken from the IG "Open positions" view
(Latest column for the price, Market value column converted from currency).
"""
from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
from rich.console import Console
from rich.table import Table

from ig_analytics.fx.provider import FXProvider
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.valuation import value_over_time

# ----------------------------------------------------------------------
# IG snapshot
# ----------------------------------------------------------------------
IG_TOTAL_GBP = 166_730.90
IG_POSITIONS_GBP = 150_400.78
IG_CASH_GBP = 16_330.12

# (yahoo_ticker, ig_currency, qty, ig_market_value_in_native_ccy, ig_latest_price_native)
# Notes on prices:
#   - GBP positions: IG shows "Latest" in pence for some tickers, GBP for others;
#     we normalise to GBP per share. The market value is always in £.
#   - USD positions: market value is in USD per the IG screenshot.
IG_POSITIONS = [
    # (ticker,  ccy,   qty,   ig_value_native, ig_price_native)
    ("ISF.L",   "GBP", 2130,   21_223.32,        9.964),    # 9.964 GBP
    ("CSPX.L",  "USD",   55,   42_889.55,      779.81),     # 779.81 USD
    ("GOOGL",   "USD",   60,   23_077.80,      384.63),
    ("NET",     "USD",  100,   21_599.00,      215.99),
    ("DOCN",    "USD",  200,   20_564.00,      102.82),
    ("INTC",    "USD",  200,   19_912.00,       99.56),
    ("IEUX.L",  "GBP",  217,    9_869.16,       45.48),     # 45.48 GBP (4548p)
    ("CRSP",    "USD",  175,    8_995.00,       51.40),
    ("RIVN",    "USD",  570,    8_595.60,       15.08),
    ("RDDT",    "USD",   50,    8_325.00,      166.50),
    ("VFEM.L",  "GBP",   92,    6_339.72,       68.91),     # 68.91 GBP (6889p)
    ("UB03.L",  "GBP",   61,    5_851.12,       95.92),
]

console = Console()


def _money(v: float, ccy: str = "£") -> str:
    return f"{ccy}{v:,.2f}"


def main() -> None:
    tx = parse_transactions()
    tr = parse_trades()
    val = value_over_time(tx, tr, freq="1d")

    fx = FXProvider()
    end = datetime.now(UTC)
    usd_to_gbp = float(
        fx.get_rate_series("USD", end - pd.Timedelta(days=10), end, freq="1d").iloc[-1]
    )

    # ------------------------------------------------------------------
    # Per-position breakdown
    # ------------------------------------------------------------------
    rows = []
    for ticker, ccy, qty, ig_val_native, ig_px_native in IG_POSITIONS:
        # Yahoo close in native ccy (already normalised: GBp -> GBP, USD as-is)
        yh_px_native = float(val.prices_native[ticker].iloc[-1])
        # Our GBP value for this ticker (from the valuation panel)
        our_val_gbp = float(val.holdings_gbp[ticker].iloc[-1])
        # IG's GBP value: GBP positions stay GBP; USD positions need today's FX
        if ccy == "USD":
            ig_val_gbp = ig_val_native * usd_to_gbp
        else:
            ig_val_gbp = ig_val_native
        # Diffs
        px_diff_native = yh_px_native - ig_px_native
        px_diff_pct = (px_diff_native / ig_px_native) if ig_px_native else 0.0
        gbp_diff = our_val_gbp - ig_val_gbp
        gbp_diff_pct = (gbp_diff / ig_val_gbp) if ig_val_gbp else 0.0
        rows.append(
            {
                "ticker": ticker,
                "ccy": ccy,
                "qty": qty,
                "ig_px": ig_px_native,
                "yh_px": yh_px_native,
                "px_diff": px_diff_native,
                "px_diff_pct": px_diff_pct,
                "ig_val_native": ig_val_native,
                "ig_val_gbp_at_today_fx": ig_val_gbp,
                "our_val_gbp": our_val_gbp,
                "gbp_diff": gbp_diff,
                "gbp_diff_pct": gbp_diff_pct,
            }
        )
    df = pd.DataFrame(rows)

    # ------------------------------------------------------------------
    # FX back-out
    # ------------------------------------------------------------------
    gbp_positions_native = sum(r["ig_val_native"] for r in rows if r["ccy"] == "GBP")
    usd_positions_native = sum(r["ig_val_native"] for r in rows if r["ccy"] == "USD")
    implied_usd_gbp_fx = (
        (IG_POSITIONS_GBP - gbp_positions_native) / usd_positions_native
        if usd_positions_native
        else 0.0
    )
    implied_gbpusd = 1.0 / implied_usd_gbp_fx if implied_usd_gbp_fx else 0.0

    # ------------------------------------------------------------------
    # Headers
    # ------------------------------------------------------------------
    console.rule("[bold]Drift analysis vs IG screenshot (02-May-2026)[/bold]")
    summary = Table(show_header=False, box=None, padding=(0, 1))
    summary.add_column("metric", style="dim")
    summary.add_column("value", justify="right")
    summary.add_row("IG total value",       _money(IG_TOTAL_GBP))
    summary.add_row("Our total value",      _money(float(val.total_gbp.iloc[-1])))
    summary.add_row("  drift",              _money(float(val.total_gbp.iloc[-1]) - IG_TOTAL_GBP))
    summary.add_row("IG positions value",   _money(IG_POSITIONS_GBP))
    summary.add_row("Our positions value",  _money(float(val.holdings_gbp.iloc[-1].sum())))
    summary.add_row("  drift",              _money(float(val.holdings_gbp.iloc[-1].sum()) - IG_POSITIONS_GBP))
    summary.add_row("IG cash",              _money(IG_CASH_GBP))
    summary.add_row("Our cash",             _money(float(val.cash_gbp.iloc[-1])))
    summary.add_row("Yahoo USD->GBP today", f"{usd_to_gbp:.6f}  (GBPUSD={1/usd_to_gbp:.4f})")
    summary.add_row("IG implied USD->GBP",  f"{implied_usd_gbp_fx:.6f}  (GBPUSD={implied_gbpusd:.4f})")
    summary.add_row("IG vs Yahoo FX gap",   f"{(usd_to_gbp/implied_usd_gbp_fx - 1):+.2%}")
    console.print(summary)

    # ------------------------------------------------------------------
    # Per-position detail table
    # ------------------------------------------------------------------
    console.rule("[bold]Per-position breakdown[/bold]")
    tbl = Table(show_lines=False)
    tbl.add_column("ticker")
    tbl.add_column("ccy", justify="center")
    tbl.add_column("qty", justify="right")
    tbl.add_column("IG px", justify="right")
    tbl.add_column("Yahoo px", justify="right")
    tbl.add_column("px diff", justify="right")
    tbl.add_column("px %", justify="right")
    tbl.add_column("IG £", justify="right")
    tbl.add_column("Our £", justify="right")
    tbl.add_column("£ diff", justify="right")
    tbl.add_column("£ %", justify="right")
    for _, r in df.sort_values("gbp_diff", key=abs, ascending=False).iterrows():
        sign_color = "red" if abs(r["gbp_diff_pct"]) > 0.02 else "yellow" if abs(r["gbp_diff_pct"]) > 0.005 else "green"
        tbl.add_row(
            r["ticker"],
            r["ccy"],
            f"{r['qty']:,}",
            f"{r['ig_px']:,.4f}",
            f"{r['yh_px']:,.4f}",
            f"{r['px_diff']:+,.4f}",
            f"{r['px_diff_pct']:+.2%}",
            f"£{r['ig_val_gbp_at_today_fx']:,.0f}",
            f"£{r['our_val_gbp']:,.0f}",
            f"[{sign_color}]£{r['gbp_diff']:+,.0f}[/{sign_color}]",
            f"[{sign_color}]{r['gbp_diff_pct']:+.2%}[/{sign_color}]",
        )
    console.print(tbl)

    # ------------------------------------------------------------------
    # Source decomposition
    # ------------------------------------------------------------------
    console.rule("[bold]Drift decomposition[/bold]")

    # 1. FX-only impact: re-value USD positions with our FX vs IG's implied FX
    fx_only_gbp_change = sum(
        r["ig_val_native"] * (usd_to_gbp - implied_usd_gbp_fx)
        for r in rows if r["ccy"] == "USD"
    )

    # 2. Price-only impact (USD positions): native price diff * qty * Yahoo FX
    px_only_usd_gbp = sum(
        (r["yh_px"] - r["ig_px"]) * r["qty"] * usd_to_gbp
        for r in rows if r["ccy"] == "USD"
    )

    # 3. Price-only impact (GBP positions): native price diff * qty
    px_only_gbp = sum(
        (r["yh_px"] - r["ig_px"]) * r["qty"]
        for r in rows if r["ccy"] == "GBP"
    )

    total_holdings_drift = sum(r["gbp_diff"] for r in rows)

    decomp = Table(show_header=False, box=None, padding=(0, 1))
    decomp.add_column("source", style="dim")
    decomp.add_column("£ impact", justify="right")
    decomp.add_row("FX (USD positions, our rate vs IG implied)", _money(fx_only_gbp_change))
    decomp.add_row("Price diff on USD positions (Yahoo vs IG)", _money(px_only_usd_gbp))
    decomp.add_row("Price diff on GBP positions (Yahoo vs IG)", _money(px_only_gbp))
    decomp.add_row("--- sum of components ---",
                   _money(fx_only_gbp_change + px_only_usd_gbp + px_only_gbp))
    decomp.add_row("Actual total holdings drift", _money(total_holdings_drift))
    console.print(decomp)


if __name__ == "__main__":
    main()
