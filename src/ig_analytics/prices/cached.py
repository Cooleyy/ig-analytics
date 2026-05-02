"""Disk-backed cache wrapper for any PriceProvider.

We persist one parquet file per (provider, symbol, frequency). On read:

  1. If the cache covers the requested range, slice and return.
  2. Otherwise fetch only the missing window, merge, persist, return slice.

This makes re-runs effectively free, and protects us from upstream rate-limits.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from ig_analytics.config import Settings

from .base import Frequency, PriceProvider


def _safe_filename(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)


def _to_utc_ts(dt: datetime) -> pd.Timestamp:
    """Coerce a possibly-naive datetime to a tz-aware UTC pandas Timestamp."""
    ts = pd.Timestamp(dt)
    if ts.tzinfo is None:
        return ts.tz_localize("UTC")
    return ts.tz_convert("UTC")


class CachedPriceProvider(PriceProvider):
    """Wrap a PriceProvider with a parquet-backed disk cache."""

    def __init__(self, inner: PriceProvider, settings: Settings | None = None) -> None:
        self.inner = inner
        self.settings = settings or Settings()
        self.settings.ensure_dirs()
        self.name = f"{inner.name}+cache"

    def _path(self, symbol: str, freq: Frequency) -> Path:
        fname = f"{_safe_filename(self.inner.name)}_{_safe_filename(symbol)}_{freq}.parquet"
        return self.settings.prices_cache_dir / fname

    def _read_cache(self, symbol: str, freq: Frequency) -> pd.DataFrame | None:
        path = self._path(symbol, freq)
        if not path.exists():
            return None
        df = pd.read_parquet(path)
        df.index = pd.to_datetime(df.index, utc=True)
        df = df.sort_index()
        df = df[~df.index.duplicated(keep="last")]
        return df

    def _write_cache(self, symbol: str, freq: Frequency, df: pd.DataFrame) -> None:
        path = self._path(symbol, freq)
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path)

    def get_history(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Frequency = "1d",
    ) -> pd.DataFrame:
        wanted_start = _to_utc_ts(start)
        wanted_end = _to_utc_ts(end)
        cached = self._read_cache(symbol, freq)
        if cached is None:
            fetched = self.inner.get_history(symbol, start, end, freq)
            if not fetched.empty:
                self._write_cache(symbol, freq, fetched)
            return fetched.loc[
                (fetched.index >= wanted_start) & (fetched.index <= wanted_end)
            ]

        cached_start = cached.index.min()
        cached_end = cached.index.max()

        # Fetch only the parts we don't have
        new_chunks: list[pd.DataFrame] = []
        if wanted_start < cached_start:
            new_chunks.append(
                self.inner.get_history(symbol, start, cached_start.to_pydatetime(), freq)
            )
        if wanted_end > cached_end:
            # leave a small overlap to avoid missing the boundary bar
            head = (cached_end - timedelta(seconds=1)).to_pydatetime()
            new_chunks.append(self.inner.get_history(symbol, head, end, freq))

        if new_chunks:
            merged = pd.concat([cached, *[c for c in new_chunks if not c.empty]], axis=0)
            merged = merged.sort_index()
            merged = merged[~merged.index.duplicated(keep="last")]
            self._write_cache(symbol, freq, merged)
            cached = merged

        return cached.loc[(cached.index >= wanted_start) & (cached.index <= wanted_end)]
