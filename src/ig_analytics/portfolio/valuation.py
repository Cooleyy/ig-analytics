"""Valuation engine.

Combines:
  * cash ledger (from transactions)
  * position ledger (from trades)
  * historical prices per ticker (PriceProvider)
  * FX rates (FXProvider, instrument_currency -> GBP)

into a time-series of total account value in GBP.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from ig_analytics.config import Settings
from ig_analytics.fx.provider import FXProvider
from ig_analytics.prices.base import Frequency, PriceProvider
from ig_analytics.prices.cached import CachedPriceProvider
from ig_analytics.prices.yfinance_provider import YFinanceProvider

from .cash_ledger import build_cash_ledger, cash_balance_series
from .positions import build_position_ledger, quantity_panel
from .symbols import SYMBOL_MAP


@dataclass
class ValuationResult:
    """Output of `value_over_time`."""

    grid: pd.DatetimeIndex
    total_gbp: pd.Series
    cash_gbp: pd.Series
    holdings_gbp: pd.DataFrame  # columns = yahoo tickers, values = GBP value per bar
    quantity: pd.DataFrame  # columns = yahoo tickers, values = shares held
    prices_native: pd.DataFrame  # columns = yahoo tickers, values = price in instrument ccy
    fx_to_gbp: dict[str, pd.Series] = field(default_factory=dict)


def _build_grid(
    transactions: pd.DataFrame,
    trades: pd.DataFrame,
    freq: Frequency,
    end: datetime | None = None,
) -> pd.DatetimeIndex:
    """Construct an aligned UTC time grid from first event to end (defaults to now)."""
    starts = []
    if not transactions.empty:
        starts.append(transactions["timestamp"].min())
    if not trades.empty:
        starts.append(trades["timestamp"].min())
    if not starts:
        raise ValueError("No transactions or trades to anchor the time grid.")
    start = min(starts)

    if end is None:
        end_ts = pd.Timestamp.now(tz="UTC")
    else:
        et = pd.Timestamp(end)
        end_ts = et.tz_localize("UTC") if et.tzinfo is None else et.tz_convert("UTC")
    pandas_freq = {"1d": "D", "1h": "h", "1m": "min"}[freq]
    return pd.date_range(start=start.normalize(), end=end_ts, freq=pandas_freq, tz="UTC")


def value_over_time(
    transactions: pd.DataFrame,
    trades: pd.DataFrame,
    *,
    freq: Frequency = "1d",
    end: datetime | None = None,
    price_provider: PriceProvider | None = None,
    fx_provider: FXProvider | None = None,
    settings: Settings | None = None,
) -> ValuationResult:
    """Compute the GBP value of cash + holdings on a regular time grid.

    Algorithm:
        1. Build a UTC grid from the earliest cash/trade event to `end`.
        2. cash_balance_series(t) = cumulative GBP cash deltas <= t
        3. quantity_panel(t)      = shares held per ticker
        4. price_panel(t, ticker) = close price (native ccy)
        5. fx(ccy, t)             = 1 unit of ccy in GBP
        6. holdings_gbp(t, ticker) = qty * price * fx
        7. total_gbp(t)           = cash + sum_over_tickers(holdings_gbp)
    """
    settings = settings or Settings()
    price_provider = price_provider or CachedPriceProvider(YFinanceProvider(), settings=settings)
    fx_provider = fx_provider or FXProvider(settings=settings)

    grid = _build_grid(transactions, trades, freq=freq, end=end)
    cash = cash_balance_series(build_cash_ledger(transactions), grid)

    pos_ledger = build_position_ledger(trades)
    qty_panel = quantity_panel(pos_ledger, grid)

    if qty_panel.empty:
        total = cash.copy()
        total.name = "total_gbp"
        return ValuationResult(
            grid=grid,
            total_gbp=total,
            cash_gbp=cash,
            holdings_gbp=pd.DataFrame(index=grid),
            quantity=qty_panel,
            prices_native=pd.DataFrame(index=grid),
        )

    # Currency lookup per yahoo ticker
    ccy_by_ticker: dict[str, str] = {}
    for sym in SYMBOL_MAP.values():
        if sym.yahoo and sym.yahoo not in ccy_by_ticker:
            ccy_by_ticker[sym.yahoo] = sym.currency

    # Fetch price history for each unique ticker over the grid range
    start_dt = grid[0].to_pydatetime()
    end_dt = grid[-1].to_pydatetime()
    price_panel = pd.DataFrame(index=grid)
    for ticker in qty_panel.columns:
        bars = price_provider.get_history(ticker, start_dt, end_dt, freq=freq)
        if bars.empty:
            price_panel[ticker] = float("nan")
            continue
        # Reindex onto our grid; forward-fill last close so weekends/non-trading hours show
        s = bars["close"].reindex(grid.union(bars.index)).ffill().reindex(grid)
        price_panel[ticker] = s.astype(float)
    price_panel = price_panel.ffill().bfill()

    # FX rates per currency we encounter
    fx_panel = pd.DataFrame(index=grid)
    needed_ccys = {ccy_by_ticker.get(t, "GBP") for t in qty_panel.columns}
    fx_series_by_ccy: dict[str, pd.Series] = {}
    for ccy in needed_ccys:
        if ccy == settings.base_currency:
            fx_panel[ccy] = 1.0
            fx_series_by_ccy[ccy] = pd.Series(1.0, index=grid, name=f"{ccy}GBP")
            continue
        s = fx_provider.get_rate_series(ccy, start_dt, end_dt, freq=freq)
        s = s.reindex(grid.union(s.index)).ffill().bfill().reindex(grid).astype(float)
        fx_panel[ccy] = s
        fx_series_by_ccy[ccy] = s

    # Holdings value in GBP, per ticker
    holdings = pd.DataFrame(index=grid)
    for ticker in qty_panel.columns:
        ccy = ccy_by_ticker.get(ticker, "GBP")
        holdings[ticker] = qty_panel[ticker] * price_panel[ticker] * fx_panel[ccy]
    holdings = holdings.fillna(0.0)

    total = cash + holdings.sum(axis=1)
    total.name = "total_gbp"

    return ValuationResult(
        grid=grid,
        total_gbp=total,
        cash_gbp=cash,
        holdings_gbp=holdings,
        quantity=qty_panel,
        prices_native=price_panel,
        fx_to_gbp=fx_series_by_ccy,
    )
