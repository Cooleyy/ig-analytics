"""PriceProvider abstract base class.

A provider returns a tidy DataFrame indexed by tz-aware UTC timestamp with
columns [open, high, low, close]. Daily/hourly are the only frequencies in
Phase 1; '1m' is opportunistic for the last few days.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Literal

import pandas as pd

Frequency = Literal["1d", "1h", "1m"]


class PriceProvider(ABC):
    """Read-only interface for historical OHLC data."""

    name: str = "base"

    @abstractmethod
    def get_history(
        self,
        symbol: str,
        start: datetime,
        end: datetime,
        freq: Frequency = "1d",
    ) -> pd.DataFrame:
        """Return OHLC bars in [start, end] at the requested frequency.

        Output:
            DataFrame indexed by 'timestamp' (tz-aware UTC), columns
            ['open', 'high', 'low', 'close']. Empty DataFrame on no data.
        """
        ...

    def supports(self, symbol: str, freq: Frequency) -> bool:
        """Override in subclasses if some symbols are out of scope."""
        return True
