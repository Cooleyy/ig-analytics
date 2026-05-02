"""yfinance-backed PriceProvider.

Free, no API key. Coverage:
  - daily      : full history for any listed ticker (US, UK ETFs, FX)
  - hourly     : last ~730 days
  - 1-minute   : last ~7 days

We use **split-adjusted but dividend-unadjusted** close prices via
`auto_adjust=False` and the raw `Close` column. Rationale: IG records every
distributed dividend separately as cash in the TransactionHistory CSV, so
adding dividend-adjusted prices on top would double-count. Accumulator ETFs
already absorb their dividends into the market price, so the raw close is
correct for them too.

Normalisation: Yahoo quotes some LSE tickers in GBp (pence). We detect this
via `Ticker.fast_info["currency"]` and divide OHLC by 100 so all GBP-quoted
prices are returned in whole pounds.
"""
from __future__ import annotations

import contextlib
import logging
from datetime import datetime, timedelta
from functools import lru_cache

import pandas as pd
import yfinance as yf

from ig_analytics.config import CACHE_DIR

from .base import Frequency, PriceProvider

# Redirect yfinance's internal sqlite cache (TZ + ISIN lookups) into our project
# cache directory; the default ~/.cache path is often non-writable in sandboxes.
_YF_CACHE_DIR = CACHE_DIR / "yfinance"
_YF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
yf.set_tz_cache_location(str(_YF_CACHE_DIR))
with contextlib.suppress(Exception):
    yf.cache.set_cache_location(str(_YF_CACHE_DIR))

# yfinance logs "possibly delisted" + "Failed download" messages at ERROR level
# for every ticker we know is delisted (CINE.L, TBK.L). Suppress everything below
# CRITICAL since the caller already handles empty DataFrames gracefully.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

_INTERVAL_MAP: dict[Frequency, str] = {
    "1d": "1d",
    "1h": "1h",
    "1m": "1m",
}


@lru_cache(maxsize=512)
def _quote_currency(symbol: str) -> str:
    """Cached lookup of the currency Yahoo quotes a symbol in (GBp / GBP / USD / ...)."""
    try:
        return str(yf.Ticker(symbol).fast_info.get("currency") or "")
    except Exception:
        return ""


def _gbp_pence_factor(symbol: str) -> float:
    """Return 100 if Yahoo quotes the symbol in pence, else 1."""
    return 100.0 if _quote_currency(symbol) == "GBp" else 1.0


class YFinanceProvider(PriceProvider):
    name = "yfinance"

    def get_history(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Frequency = "1d",
    ) -> pd.DataFrame:
        # yfinance's `end` is exclusive for daily; pad by one day to include the requested end.
        padded_end = end + timedelta(days=1)
        try:
            df = yf.download(
                symbol,
                start=start,
                end=padded_end,
                interval=_INTERVAL_MAP[freq],
                auto_adjust=False,
                progress=False,
                threads=False,
                group_by="column",
            )
        except Exception:
            # yfinance occasionally throws on transient Yahoo errors; treat as empty
            return _empty()

        if df is None or df.empty:
            return _empty()

        # If a single ticker was requested, columns may still be a MultiIndex
        if isinstance(df.columns, pd.MultiIndex):
            try:
                df = df.xs(symbol, level=1, axis=1)
            except KeyError:
                df.columns = df.columns.get_level_values(0)

        df = df.rename(columns=str.lower)[["open", "high", "low", "close"]].copy()
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        df.index.name = "timestamp"

        factor = _gbp_pence_factor(symbol)
        if factor != 1.0:
            df = df / factor
        return df


def _empty() -> pd.DataFrame:
    df = pd.DataFrame(columns=["open", "high", "low", "close"])
    df.index = pd.DatetimeIndex([], tz="UTC", name="timestamp")
    return df
