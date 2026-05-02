# ig-analytics

A Python package + Streamlit dashboard for analysing your **IG.com** share-dealing
CSV exports. Reconstructs your cash and position history, fetches historical
prices via `yfinance`, and produces interactive Plotly charts of:

- Total account value over time (cash + holdings, in GBP)
- Holdings allocation (treemap + stacked area)
- Unrealized P&L per holding
- Monthly cashflow broken down by category (deposits, dividends, fees, taxes…)

## Phase 1 (current)

- Single price provider: **yfinance** (free, no API key)
  - Daily for full history, hourly for the last ~2 years, 1-min for the last week
- USD positions converted to GBP via Yahoo's `GBPUSD=X` series
- Disk-cached parquet under `cache/prices/` (zero-cost re-runs)
- CLI + Streamlit dashboard

## Quick start

```bash
# 1. Install (uses uv, see https://docs.astral.sh/uv)
uv sync

# 2. Drop the three IG CSV exports into ./data/
#    - TransactionHistory-*.csv
#    - TradeHistory-*.csv
#    - ActivityHistory-*.csv

# 3. Print the headline summary
uv run ig-analytics summary

# 4. Build all charts at once (writes self-contained HTML under ./charts/)
#    Existing *.html in that folder move to charts/old/<timestamp>/ first so only
#    the fresh run sits at the top level (see --no-archive to skip moving).
uv run ig-analytics charts --out charts

# Or individual charts:
# uv run ig-analytics account-chart  --output charts/account_value.html
# uv run ig-analytics holdings-chart --output charts/holdings.html
# uv run ig-analytics pnl-chart      --output charts/pnl.html
# uv run ig-analytics cashflow-chart --output charts/cashflow.html

# 5. Or launch the unified dashboard
uv run ig-analytics dashboard
# alternatively: uv run streamlit run src/ig_analytics/streamlit_app.py
```

## Layout

```
src/ig_analytics/
  config.py              # paths + settings
  parsers/
    transactions.py      # TransactionHistory parser (categorises every row)
    trades.py            # TradeHistory parser (per-fill detail)
    activity.py          # ActivityHistory parser (epic <-> market name map)
  portfolio/
    symbols.py           # IG MarketName -> Yahoo ticker + currency
    cash_ledger.py       # GBP cash balance over time
    positions.py         # per-ticker share-quantity ledger
    valuation.py         # cash + sum(qty * price * fx) -> total GBP series
  prices/
    base.py              # PriceProvider abstract interface
    yfinance_provider.py # yfinance backend (handles GBp normalisation)
    cached.py            # disk-cached parquet wrapper
  fx/
    provider.py          # USD/EUR -> GBP via yfinance FX pairs
  analysis/
    metrics.py           # cashflow + realized/unrealized P&L
  charts/
    builders.py          # Plotly chart builders
  cli.py                 # Typer CLI entry point
  streamlit_app.py       # unified Streamlit dashboard
```

## Phase 2 (planned)

- `HFDataProvider` for US 1-min bars back to 2002 (hourly aggregated)
- `PolygonProvider` for full-tape US 1h/1m for the last 2 years
- Provider resolver that picks the best source per (symbol, freq, range)

## Notes on data accuracy

- Cash balances reconcile **exactly** with IG's "Funds available" figure (every
  transaction category contributes; sanity check: GBP £16,330.12 in current data).
- Position quantities reconcile exactly with the IG "Open positions" view.
- **`SYMBOL_MAP.currency` must match the `TradeHistory` `Currency` column** on the
  latest fill — LSE-listed instruments are not necessarily GBP-priced (e.g. the
  USD-acc iShares Core FTSE 100 class uses `ISFD.L`, Vanguard Emerging EUR uses
  `VFEM.DE`). Wrong share-class tickers dwarf any FX-quote timing issue.
- After correct tickers, holdings GBP totals track IG within a few hundred
  pounds: residual drift is Yahoo EOD closes + `GBPUSD=X` / `GBPEUR=X` vs IG's
  consolidated valuation FX.
- Yahoo quotes some LSE ETFs in pence (`GBp`) — the `YFinanceProvider` auto-detects
  this and normalises to whole GBP.
- yfinance is used with `auto_adjust=False` so prices match IG's market value.
  Dividends are captured separately in the cash ledger to avoid double-counting.
- **FIFO P&L (CLI summary + dashboard “Lifetime P&L”)** merges all IG fills that
  map to the same Yahoo ticker chronologically (`cost_proceeds_gbp` per share cost),
  including across multiple IG `market_name` lines (24h vs all-sessions duplicates).
  **Dividends, interest, and transfers are not included** — they remain in monthly
  cashflow. `total_pct` uses cumulative abs buy notionals as the denominator for
  that bucket.
