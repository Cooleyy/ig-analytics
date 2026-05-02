# ig-analytics

A Python package and **Streamlit** dashboard for analysing **IG.com** share-dealing **CSV exports**. It rebuilds cash and positions in GBP, pulls prices from **yfinance**, and surfaces **account value**, **holdings**, **FIFO trading P&amp;L** (realised + unrealised), and **monthly cashflow**.

## Features

| Area | What you get |
|------|----------------|
| **Cash & valuation** | Time series of total account value (cash + holdings in GBP), aligned with parsed transactions and trades. |
| **symbol map** | IG `market_name` → Yahoo ticker + currency (`symbols.py`); extended-hour duplicate names share one FIFO book. |
| **Holdings** | Treemap and stacked-area-by-ticker charts; table of open positions with market value, FIFO cost basis, unrealised P&amp;L and %. |
| **FIFO P&amp;L** | One chronological cost book per Yahoo ticker from `cost_proceeds_gbp`; partial sells show realised on the closed lots; **lifetime** table = realised + unrealised on what is still open. |
| **Lifetime table** | Per ticker: `open_qty`, realised, market value, unrealised, **total** (trading P&amp;L from fills), optional `total_pct` vs cumulative buy notionals. **Unpriced** rows (e.g. some rights lines) have no Yahoo price; unreal shows as **—**. |
| **CLI `summary`** | Account headline metrics (value, deposits, total/realised/unrealised P&amp;L, dividends, fees, taxes), **current holdings**, **lifetime P&amp;L** + **TOTAL** row, passive **CSPX.L** + **VUKE** benchmarks vs IG, plus **per-cash-deposit** rows for hypothetical **CSPX.L** only (value today and % vs deposit-day close). |
| **Benchmark vs index** | **Streamlit › Benchmark**: **CSPX.L** (USD iShares S&amp;P 500 UCITS) and/or **VUKE.L** buy-and-hold from **cash_in** / **cash_out** (`benchmark_compare` / `benchmark_compare_both`; combined chart `benchmark_both_indices_chart`). CSPX converts via **`GBPUSD=X`**. **`charts`** / **`benchmark-chart`** write **`benchmark.html`**. |
| **Streamlit** | Tabs: Overview, **Benchmark**, Holdings, P&amp;L, Cash flow, Trade log — Plotly + tables as above; P&amp;L tab has lifetime bar chart (**TOTAL** bar). |
| **Standalone HTML charts** | `charts` CLI writes self-contained Plotly HTML (archive old files under `old/<timestamp>/` by default). |
| **Cashflow analytics** | Transaction categories (deposits, dividends, interest, commissions, tax, custody, FX fees, …) and monthly stacked cashflow chart. |
| **Cache** | Parquet cache under `cache/prices/` for cheap re-runs. |
| **`refresh-prices`** | CLI to pre-warm the price cache for currently mapped tickers. |

**Included in FIFO lifetime totals:** trading gains/losses from share fills only.  
**Excluded (by design):** dividends, interest — those appear under **cashflow** / headline summary, not duplicated in per-instrument lifetime totals.

ETF proxies use dividend-unadjusted closes (consistent with valuations). The benchmark ignores **trade** / **commission** ledger lines so only **external cash** drives the hypothetical index sleeve.

## What you need

- **Python** with [`uv`](https://docs.astral.sh/uv) (see `pyproject.toml`).
- Under **`./data/`** (or paths in `config`):
  - `TransactionHistory-*.csv`
  - `TradeHistory-*.csv`
  - `ActivityHistory-*.csv`

## Quick start

```bash
uv sync

# Headline metrics + holdings + lifetime P&L table (with TOTAL row)
uv run ig-analytics summary

# Pre-warm yfinance-backed cache for held tickers
uv run ig-analytics refresh-prices

# Export Plotly charts to ./charts/ (includes account_vs_cspx.html + benchmark.html, etc.)
uv run ig-analytics charts --out charts
# uv run ig-analytics account-vs-cspx-chart --output charts/account_vs_cspx.html

# Interactive dashboard (browser)
uv run ig-analytics dashboard
# or: uv run streamlit run src/ig_analytics/streamlit_app.py
```

## CLI commands

| Command | Purpose |
|---------|---------|
| `summary` | Rich tables: account summary, current holdings (unrealised), lifetime FIFO P&amp;L by instrument + **TOTAL**. |
| `dashboard` | Start Streamlit. |
| `refresh-prices` | Fetch recent daily bars for tickers seen in trades (cache). |
| `charts` | Write `account_value.html`, **`account_vs_cspx.html`** (IG total vs passive **CSPX.L** only), `holdings_treemap.html`, optional `holdings_stacked.html` (`--holdings-area` / `--no-holdings-area`), `pnl.html` (lifetime FIFO bars + **TOTAL** bar), **`benchmark.html`** (IG vs **CSPX.L** + **VUKE.L**), `cashflow.html`. Flags: `--out`, `--archive` / `--no-archive`. |
| `account-chart` | Single file: account value over time (stacked cash + holdings + total). |
| `account-vs-cspx-chart` | **`account_vs_cspx.html`**: IG total GBP vs hypothetical **CSPX.L** (same deposit/withdraw model). |
| `holdings-chart` | Treemap (default) or `--over-time` stacked area. |
| `pnl-chart` | Lifetime FIFO P&amp;L bar chart HTML. |
| `benchmark-chart` | **`benchmark.html`**: IG account vs passive **CSPX.L** (S&amp;P 500 UCITS) and **VUKE.L**. |
| `cashflow-chart` | Monthly cashflow HTML. |

## Streamlit tabs

1. **Overview** — Account value chart (cash + holdings); lifetime cashflow-style totals table; last 30 days value change.
2. **Benchmark** — **IG vs CSPX.L value over time** (two curves); optional **VUKE** via radio; GBP excess captions; per-deposit **CSPX.L** uplift table only.
3. **Holdings** — Treemap, holdings value over time, unrealised P&amp;L detail table.
4. **P&amp;L** — Lifetime FIFO bar chart (per ticker + **TOTAL**), full lifetime dataframe.
5. **Cash flow** — Monthly category chart, raw transaction rows.
6. **Trade log** — Parsed trade fills (timestamps, direction, quantities, GBP consideration, FX rate).

## Project layout

```
src/ig_analytics/
  config.py
  parsers/           # transactions, trades, activity
  portfolio/           # symbols, cash_ledger, positions, valuation
  analysis/
    fifo.py             # unified per-ticker FIFO from trades
    metrics.py          # cashflow, portfolio returns, lifetime_pnl_by_ticker, …
    benchmark.py       # passive index vs account (deposit/withdraw buy-and-hold)
  prices/              # yfinance + disk cache
  fx/
  charts/builders.py   # Plotly figures
  cli.py
  streamlit_app.py
```

## Phase 1 stack

- **Prices:** yfinance (daily grid for valuation; hourly/1m available in provider for other use).
- **FX:** USD/EUR → GBP via Yahoo FX pairs (e.g. `GBPUSD=X`).
- **Prices on disk:** `cache/prices/*.parquet`.

## Phase 2 (planned)

- `HFDataProvider` for US 1-min history (hourly aggregate).
- `PolygonProvider` for denser US intraday.
- Resolver to pick provider per symbol and range.

## Notes on data accuracy

- Cash reconstructed from categorized transactions aims to reconcile with IG’s funds figure when mappings are correct.
- **`SYMBOL_MAP.currency`** must match each instrument’s **`TradeHistory`** `Currency`**. US/EUR-listed LSE ETFs need the right Yahoo share class (`ISFD.L`, `VFEM.DE`, etc.).
- Yahoo **GBp** LSE listings are normalised to whole GBP where applicable.
- **`auto_adjust=False`** on equity history so splits/dividends align with how IG quotes market value; dividends stay in **cash ledger** / cashflow.

### FIFO quirks

- **Multi-line IG names** (24h vs all sessions) that map to one ticker share **one FIFO book** (sorted by fill time).
- **Corporate-action / rights** lines sometimes repeat with spelling variants; known easyJet-style variants are merged to one **unpriced** bucket (`yahoo=None`).
- **`total_pct`** is `total_gbp / gross abs buy notionals` for that bucket — useful as a coarse per-name return, not tax advice.

