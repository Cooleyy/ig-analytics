"""Parse the IG TradeHistory CSV.

The CSV has one row per executed trade fill, with quantity, price, currency,
conversion rate, and net cost/proceeds in the account base currency (GBP).

NOTE on price units: IG CSV prices are quoted in the smallest currency unit
(pence for GBP, cents for USD). e.g. Intel @ `9356` = $93.56. We expose both
the raw quoted value and the normalised price (`price_native`) in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ig_analytics.config import Settings, find_csv

# Currencies whose IG-quoted price uses sub-units (pence/cents) per share.
# All equity tickers we have so far are quoted this way; futures/indices may differ.
_SUBUNIT_CURRENCIES = {"GBP", "USD", "EUR", "GBp", "USc"}


def _parse_trade_dt(text_date: str, time_str: str) -> datetime:
    """Combine 'DD-MM-YYYY' + 'HH:MM:SS' (London local) into UTC datetime.

    IG report timestamps are in UK time; the matching DateUtc on the
    TransactionHistory rows then carry the conversion. For trades we treat
    the local time as UTC for now - the daily/hourly resolution we need
    isn't sensitive to the BST offset.
    """
    dt = datetime.strptime(f"{text_date} {time_str}", "%d-%m-%Y %H:%M:%S")
    return dt.replace(tzinfo=UTC)


def _to_native_price(quoted: float, currency: str) -> float:
    """Convert IG's quoted price (in sub-units) to actual currency units."""
    if currency in _SUBUNIT_CURRENCIES:
        return quoted / 100.0
    return quoted


@dataclass(frozen=True)
class TradesParseResult:
    df: pd.DataFrame
    csv_path: Path


def parse_trades(
    csv_path: Path | None = None, *, settings: Settings | None = None
) -> pd.DataFrame:
    """Parse the IG TradeHistory CSV.

    Returns a DataFrame with these columns:
        timestamp           : datetime (UTC, from TextDate + Time)
        market_name         : raw Market column
        direction           : 'BUY' / 'SELL'
        quantity            : signed integer share count (negative for sells)
        price_quoted        : raw IG-quoted price (pence/cents)
        price_native        : actual price in the instrument currency (e.g. dollars)
        currency            : instrument currency (USD / GBP / ...)
        consideration       : Consideration column (gross in instrument currency)
        commission          : Commission column (in instrument currency, signed)
        charges             : Charges column (in instrument currency, signed)
        cost_proceeds_gbp   : net cash impact in GBP (signed; negative for buys)
        conversion_rate     : FX rate used at the time (instrument_ccy -> GBP)
        order_type          : LIMIT / MARKET
        venue_id            : XLON / XOFF / etc.
        settlement_date     : datetime (date only)
        order_id            : Order ID column
    """
    settings = settings or Settings()
    if csv_path is None:
        csv_path = find_csv("TradeHistory", settings=settings)

    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    raw.columns = [c.strip() for c in raw.columns]

    def _f(col: str) -> pd.Series:
        return pd.to_numeric(raw[col].replace({"": "0", "-": "0"}), errors="coerce").fillna(0.0)

    timestamps = [
        _parse_trade_dt(d, t) for d, t in zip(raw["TextDate"], raw["Time"], strict=True)
    ]
    qty = _f("Quantity").astype(int)
    price_quoted = _f("Price")
    currency = raw["Currency"].fillna("").str.strip()
    price_native = [
        _to_native_price(q, c) for q, c in zip(price_quoted, currency, strict=True)
    ]
    direction = raw["Direction"].fillna("").str.strip().str.upper()
    settle = pd.to_datetime(raw["Settlement date"], format="%d-%m-%Y", errors="coerce", utc=True)

    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(timestamps, utc=True),
            "market_name": raw["Market"].fillna(""),
            "direction": direction,
            "quantity": qty,
            "price_quoted": price_quoted,
            "price_native": price_native,
            "currency": currency,
            "consideration": _f("Consideration"),
            "commission": _f("Commission"),
            "charges": _f("Charges"),
            "cost_proceeds_gbp": _f("Cost/Proceeds"),
            "conversion_rate": _f("Conversion rate"),
            "order_type": raw["Order type"].fillna(""),
            "venue_id": raw["Venue ID"].fillna(""),
            "settlement_date": settle,
            "order_id": raw["Order ID"].fillna(""),
        }
    )
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    return df
