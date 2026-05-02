"""Parse the IG TransactionHistory CSV into a tagged DataFrame.

The CSV has one row per cash event (deposits, trades, dividends, fees, etc.).
We tag each row with a `category` so downstream metrics can sum cleanly.

Categories:
  - cash_in        : external deposits (Card payment) and inter-account transfers in
  - cash_out       : external withdrawals
  - trade          : Client Consideration rows (cash leg of a buy/sell)
  - dividend       : Dividend rows
  - commission     : "Share Dealing Commissions"
  - tax            : SDRT, PTM Levy, Section 31 Fee
  - interest       : "Cash Interest Paid To Client"
  - custody_fee    : "Custody Fee"
  - fx_fee         : explicit FX-related fees if any
  - other          : fallback
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ig_analytics.config import Settings, find_csv

CATEGORY_DTYPE = pd.CategoricalDtype(
    categories=[
        "cash_in",
        "cash_out",
        "trade",
        "dividend",
        "commission",
        "tax",
        "interest",
        "custody_fee",
        "fx_fee",
        "other",
    ],
    ordered=False,
)

_AMOUNT_RE = re.compile(r"^[\s£$]*\(?(-?)([\d,]+(?:\.\d+)?)\)?\s*$")


def _parse_gbp_amount(raw: object) -> float:
    """Parse a `PL Amount` cell like '£3,442.93', '£-0.07', or '"-£10.00"'.

    Returns float in GBP. Raises on unparseable input.
    """
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return 0.0
    s = str(raw).strip().replace("\u00a3", "").replace(",", "")
    if s in {"", "-"}:
        return 0.0
    sign = 1.0
    if s.startswith("-"):
        sign = -1.0
        s = s[1:]
    elif s.startswith("(") and s.endswith(")"):
        sign = -1.0
        s = s[1:-1]
    try:
        return sign * float(s)
    except ValueError as exc:
        raise ValueError(f"Cannot parse GBP amount: {raw!r}") from exc


def _classify(summary: str, market_name: str) -> str:
    """Map (Summary, MarketName) to one of CATEGORY_DTYPE.categories."""
    s = (summary or "").strip()
    m = (market_name or "").strip()

    # Summary tells us most of the story
    if s == "Cash In":
        return "cash_in"
    if s == "Cash Out":
        return "cash_out"
    if s == "Inter Account Transfers":
        # Funds Transfer from/to another account; positive = in, negative = out
        return "cash_in"  # sign carries direction
    if s == "Client Consideration":
        return "trade"
    if s == "Dividend":
        return "dividend"
    if s == "Share Dealing Commissions":
        return "commission"
    if s == "SDRT" or s == "PTM Levy":
        return "tax"

    # Empty Summary - fall back to MarketName patterns
    if "Section 31 Fee" in m:
        return "tax"
    if m.startswith("Cash Interest Paid To Client"):
        return "interest"
    if m.startswith("Custody Fee"):
        return "custody_fee"

    return "other"


@dataclass(frozen=True)
class TransactionsParseResult:
    df: pd.DataFrame
    csv_path: Path


def parse_transactions(
    csv_path: Path | None = None, *, settings: Settings | None = None
) -> pd.DataFrame:
    """Parse the IG TransactionHistory CSV.

    Returns a DataFrame with these columns:
        timestamp     : pandas datetime (UTC)
        category      : categorical (see module docstring)
        summary       : raw Summary column
        market_name   : raw MarketName column
        amount_gbp    : signed GBP amount
        transaction_type : DEPO / WITH (raw)
        reference     : IG reference id
        currency_iso  : underlying currency ISO code (always GBP for the cash leg)
        raw_text_date : original DD/MM/YY string

    Sorted ascending by timestamp.
    """
    settings = settings or Settings()
    if csv_path is None:
        csv_path = find_csv("TransactionHistory", settings=settings)

    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    raw.columns = [c.strip() for c in raw.columns]

    summary = raw["Summary"].fillna("")
    market = raw["MarketName"].fillna("")

    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(raw["DateUtc"], utc=True, errors="coerce"),
            "category": [_classify(s, m) for s, m in zip(summary, market, strict=True)],
            "summary": summary,
            "market_name": market,
            "amount_gbp": [_parse_gbp_amount(v) for v in raw["PL Amount"]],
            "transaction_type": raw["Transaction type"].fillna(""),
            "reference": raw["Reference"].fillna(""),
            "currency_iso": raw["CurrencyIsoCode"].fillna("GBP"),
            "raw_text_date": raw["TextDate"].fillna(""),
        }
    )
    df["category"] = df["category"].astype(CATEGORY_DTYPE)

    bad = df["timestamp"].isna()
    if bad.any():
        raise ValueError(f"Could not parse DateUtc for {int(bad.sum())} row(s) in {csv_path}")

    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    return df
