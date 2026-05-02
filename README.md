# ig-analytics

Python tools and a **Streamlit** dashboard for analysing **IG.com** share-dealing **CSV exports**. The pipeline reconstructs cash and positions in GBP, prices holdings via **yfinance** (with a local parquet cache), and surfaces **account value over time**, **current holdings**, **FIFO trading P&amp;L** (realised and unrealised), **passive index benchmarks** (CSPX.L / VUKE.L), and **monthly cashflow**.

**Interface:** a **Typer** CLI (`ig-analytics`) for tables and HTML charts, plus **`dashboard`** to launch Streamlit.

## Features

| Area | What you get |
|------|----------------|
| **Cash & valuation** | Daily total account value (cash + holdings in GBP), aligned with parsed transactions and trades. |
| **Symbol map** | IG `market_name` → Yahoo ticker + currency (`portfolio/symbols.py`); duplicate venue names for the same instrument share one FIFO book. |
| **Holdings** | Treemap and optional stacked-area-over-time charts; tables with market value, FIFO cost basis, unrealised P&amp;L and %. |
| **FIFO P&amp;L** | Per-Yahoo-ticker cost book from trade fills; partial sells realise P&amp;L on closed lots; **lifetime** row = realised + unrealised on open quantity. |
| **Lifetime table** | Per ticker: `open_qty`, realised, market value, unrealised, **total**, optional `total_pct` vs cumulative buy notionals. **Unpriced** buckets (e.g. some rights lines) show unrealised as **—**. |
| **CLI `summary`** | Headline metrics, **current holdings**, **lifetime P&amp;L** + **TOTAL**, passive **CSPX.L** + **VUKE** benchmarks vs your account, and **per cash deposit** hypothetical **CSPX.L** uplift rows. |
| **Benchmarks** | Deposit/withdraw-only buy-and-hold vs **CSPX.L** and/or **VUKE.L** (`analysis/benchmark.py`); USD sleeve converts via **`GBPUSD=X`**. Streamlit **Benchmark** tab + **`benchmark-chart`** / **`charts`**. |
| **Streamlit** | Tabs: Overview, Benchmark, Holdings, P&amp;L, Cash flow, Trade log — Plotly charts and tables (see below). |
| **Standalone HTML** | **`charts`** writes a bundle of Plotly HTML files; **`--archive`** moves prior top-level `*.html` under `old/<timestamp>/`. |
| **Cashflow** | Transaction categories (deposits, dividends, interest, commissions, tax, custody, FX fees, …) and monthly chart. |
| **Cache** | `cache/prices/*.parquet` for faster reruns. |
| **`refresh-prices`** | Pre-warm daily bars for tickers currently in `TradeHistory` (default window: last **60** days, configurable). |

**FIFO lifetime totals** include trading gains/losses from **share fills** only. **Dividends and interest** appear in **cashflow** / headline summary, not duplicated in per-instrument lifetime totals.

ETF history uses **dividend-unadjusted** closes where relevant for consistency with IG-style valuations. Benchmark curves use **external cash** from transactions (`cash_in` / `cash_out`); internal trade rows do not fund the hypothetical index sleeve.

## Requirements

- **Python 3.14+** (see `.python-version` and `pyproject.toml`).
- **[uv](https://docs.astral.sh/uv)** for environments and `uv run`.
- IG export CSVs under **`./data/`** (gitignored), typically:
  - `TransactionHistory-*.csv`
  - `TradeHistory-*.csv`
  - `ActivityHistory-*.csv` (used by helpers/tests; core CLI valuation uses transactions + trades)

## Quick start

```bash
uv sync

uv run ig-analytics summary

uv run ig-analytics refresh-prices

uv run ig-analytics charts --out charts

uv run ig-analytics dashboard
# or: uv run streamlit run src/ig_analytics/streamlit_app.py
```

## CLI commands

| Command | Purpose |
|---------|---------|
| `summary` | Rich tables: account summary, holdings, lifetime FIFO P&amp;L + **TOTAL**, benchmarks, per-deposit CSPX table. |
| `dashboard` | Start Streamlit (`streamlit run …/streamlit_app.py`). |
| `refresh-prices` | Refresh cached daily prices for held tickers (`--days`, default 60). |
| `charts` | Writes **`account_value.html`**, **`account_vs_cspx.html`**, **`holdings_treemap.html`**, optional **`holdings_stacked.html`** (`--holdings-area` / `--no-holdings-area`), **`pnl.html`**, **`benchmark.html`**, **`cashflow.html`**. Flags: `--out`, `--archive` / `--no-archive`. |
| `account-chart` | Single file: account value over time (default output name `account_value.html`). |
| `account-vs-cspx-chart` | IG vs passive CSPX sleeve (`account_vs_cspx.html`). |
| `holdings-chart` | Treemap (default) or `--over-time` stacked area (`holdings.html`). |
| `pnl-chart` | Lifetime FIFO bar chart (`pnl.html`). |
| `benchmark-chart` | IG vs CSPX.L + VUKE.L (`benchmark.html`). |
| `cashflow-chart` | Monthly cashflow (`cashflow.html`). |

## Streamlit tabs

1. **Overview** — Account value chart; lifetime totals table; headline metrics.
2. **Benchmark** — IG vs CSPX.L (and VUKE option); per-deposit CSPX uplift table.
3. **Holdings** — Treemap, holdings over time, unrealised P&amp;L table.
4. **P&amp;L** — Lifetime FIFO bars + **TOTAL**, full dataframe.
5. **Cash flow** — Monthly category chart, raw rows.
6. **Trade log** — Parsed fills (time, direction, qty, GBP consideration, FX).

## Project layout

```
src/ig_analytics/
  config.py              # paths, optional Phase 2 env (dotenv)
  parsers/               # transactions, trades, activity
  portfolio/             # symbols, cash_ledger, positions, valuation
  analysis/              # fifo, metrics, benchmark
  prices/                # yfinance + parquet cache
  fx/
  charts/builders.py     # Plotly figures
  cli.py
  streamlit_app.py
scripts/                 # optional dev / probe utilities (not required at runtime)
tests/
```

## Stack

**Current:** yfinance for EOD-style prices; Yahoo FX pairs for cross-currency; parquet under `cache/prices/`.

**Planned (Phase 2):** optional denser US intraday providers (`HFDataProvider`, `PolygonProvider`) once wired — env placeholders in `.env.example`.

## Developing

```bash
uv sync --all-groups
uv run ruff check src tests
uv run pytest
```

## Privacy / safe to push

Do **not** commit:

- **`.env`** — ignored; optional future API keys only.
- **`./data/`** — IG CSVs (account identifiers, full history); **ignored**.
- **`./cache/`** — ignored.
- **`*.html`** — generated charts may embed portfolio detail; **ignored** (do not `git add -f` chart outputs).

This repo’s tracked files are source + tests + lockfile only. **`pyproject.toml`** authors list is name-only (no email in metadata). Before `git push`, run **`git status`** and confirm no secrets or `data/` paths appear as staged.

## Notes on data accuracy

- Cash from categorised transactions should reconcile with IG when category mappings match.
- **`SYMBOL_MAP.currency`** must align with **`TradeHistory`** `Currency`**. Some instruments need the correct Yahoo listing (`ISFD.L`, `VFEM.DE`, etc.).
- Yahoo **GBp** listings are normalised to whole GBP where applicable.
- **`auto_adjust=False`** on equity history so splits/dividends align with IG-style marks; dividends remain in the cash ledger / cashflow.

### FIFO quirks

- Multiple IG `market_name` strings mapping to one ticker share **one FIFO book** (ordered by fill time).
- Corporate-action / rights lines may have spelling variants; known merges collapse to one **unpriced** bucket.
- **`total_pct`** is a coarse return vs buy notionals, not tax advice.
