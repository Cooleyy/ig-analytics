"""FX rate provider.

For Phase 1 we use the same yfinance-backed pipeline as equities, mapping
each currency pair to its Yahoo symbol. We standardise to '<from> -> GBP'
rates (since GBP is the account base currency), inverting Yahoo's symbol
convention as needed.

Yahoo symbol convention: 'GBPUSD=X' = 1 GBP in USD. So:
    USD -> GBP rate at time t = 1 / GBPUSD=X close at t

Cached via the same parquet cache as equities.
"""
from __future__ import annotations

from datetime import datetime
from typing import Final

import pandas as pd

from ig_analytics.config import Settings
from ig_analytics.prices.cached import CachedPriceProvider
from ig_analytics.prices.yfinance_provider import YFinanceProvider

# from-currency -> Yahoo FX symbol (X-quotes are 1 unit of LHS in RHS)
_YF_FX_SYMBOLS: Final[dict[str, str]] = {
    "USD": "GBPUSD=X",  # 1 GBP in USD; we invert
    "EUR": "GBPEUR=X",
    "GBP": "",  # identity
}


class FXProvider:
    """Returns time-series FX rates of `from_ccy -> GBP`."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self._yf = CachedPriceProvider(YFinanceProvider(), settings=self.settings)

    def get_rate_series(
        self,
        from_ccy: str,
        start: datetime,
        end: datetime,
        freq: str = "1d",
    ) -> pd.Series:
        """Return a tz-aware UTC Series of `from_ccy -> GBP` close rates.

        For GBP -> GBP returns a single-row constant Series of 1.0 covering
        the requested range (caller will reindex).
        """
        from_ccy = from_ccy.upper()
        if from_ccy == self.settings.base_currency:
            idx = pd.date_range(start, end, freq="D" if freq == "1d" else "h", tz="UTC")
            return pd.Series(1.0, index=idx, name="GBPGBP")

        if from_ccy not in _YF_FX_SYMBOLS:
            raise KeyError(f"No FX symbol configured for {from_ccy}->GBP")

        yf_symbol = _YF_FX_SYMBOLS[from_ccy]
        bars = self._yf.get_history(yf_symbol, start, end, freq=freq)  # type: ignore[arg-type]
        if bars.empty:
            return pd.Series(dtype=float, name=f"{from_ccy}GBP")

        # Yahoo gives GBP/<from>; invert to <from>/GBP
        series = 1.0 / bars["close"]
        series.name = f"{from_ccy}GBP"
        return series
