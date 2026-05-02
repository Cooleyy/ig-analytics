"""Parse the IG ActivityHistory CSV.

For Phase 1 the only thing we use this file for is the TextEpic -> MarketName
mapping, which lets us bridge IG's internal instrument codes (e.g.
'UB.D.INTC.CASH.IP') to the human-readable market names that appear in the
trades and transactions CSVs.
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ig_analytics.config import Settings, find_csv


def _parse_activity_dt(text_date: str, time_str: str) -> datetime:
    dt = datetime.strptime(f"{text_date} {time_str}", "%d/%m/%y %H:%M")
    return dt.replace(tzinfo=UTC)


def parse_activity(
    csv_path: Path | None = None, *, settings: Settings | None = None
) -> pd.DataFrame:
    """Parse the IG ActivityHistory CSV.

    Returns a DataFrame with these columns:
        timestamp     : datetime (UTC)
        text_epic     : IG epic code (e.g. 'UB.D.INTC.CASH.IP')
        deal_id       : Deal id
        activity_id   : Activity history id
        activity_type : Order / Full Fill / Partial Fill / Placing / Replacing
        market_name   : human-readable instrument name
        result        : raw Result string
        channel       : Web / API / etc.
        currency      : £ / $ / etc.
        size          : signed integer share count
        level         : price level
        action_status : ACCEPT / REJECT
    """
    settings = settings or Settings()
    if csv_path is None:
        csv_path = find_csv("ActivityHistory", settings=settings)

    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    raw.columns = [c.strip() for c in raw.columns]

    timestamps = [
        _parse_activity_dt(d, t) for d, t in zip(raw["Date"], raw["Time"], strict=True)
    ]
    df = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(timestamps, utc=True),
            "text_epic": raw["TextEpic"].fillna(""),
            "deal_id": raw["DealId"].fillna(""),
            "activity_id": raw["ActivityHistoryId"].fillna(""),
            "activity_type": raw["ActivityType"].fillna(""),
            "market_name": raw["MarketName"].fillna(""),
            "result": raw["Result"].fillna(""),
            "channel": raw["Channel"].fillna(""),
            "currency": raw["Currency"].fillna(""),
            "size": raw["Size"].astype(float).astype(int),
            "level": raw["Level"].astype(float),
            "action_status": raw["ActionStatus"].fillna(""),
        }
    )
    df = df.sort_values("timestamp", kind="stable").reset_index(drop=True)
    return df


def epic_to_market_name(activity_df: pd.DataFrame) -> dict[str, str]:
    """Build the TextEpic -> MarketName mapping observed in the activity log."""
    pairs = (
        activity_df[["text_epic", "market_name"]]
        .drop_duplicates(subset="text_epic", keep="last")
        .itertuples(index=False, name=None)
    )
    return dict(pairs)
