"""Compare realised account curves to passive index buy-and-hold (external cash flows only).

Treats IG **cash_in** / **cash_out** rows as money entering or leaving the account.
Each flow is mirrored by buying or selling hypothetical units of an ETF priced in
native currency (**CSPX.L** USD, **VUKE.L** GBP close, ``auto_adjust=False`` style via
:yfinance:, matching the rest of the stack).

Trading P&amp;L, dividends inside the brokerage, and intra-account reallocations tied
to **trade** category are intentionally ignored — the benchmark sees only deposits
and withdrawals.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

import pandas as pd

from ig_analytics.config import Settings
from ig_analytics.fx.provider import FXProvider
from ig_analytics.portfolio.valuation import ValuationResult
from ig_analytics.prices.base import Frequency
from ig_analytics.prices.cached import CachedPriceProvider
from ig_analytics.prices.yfinance_provider import YFinanceProvider

BenchmarkKey = Literal["SPX", "FTSE100"]

_YAHOO_ETF_BY_KEY: Final[dict[BenchmarkKey, tuple[str, str]]] = {
    "SPX": ("CSPX.L", "USD"),
    "FTSE100": ("VUKE.L", "GBP"),
}

_LABEL_SHORT: Final[dict[BenchmarkKey, str]] = {
    "SPX": "S&P 500 (CSPX.L)",
    "FTSE100": "FTSE 100 (VUKE.L)",
}

# Column prefixes for ``cash_deposit_tranche_table`` outputs
_TRANCHE_COL_PREFIX: Final[dict[BenchmarkKey, str]] = {
    "SPX": "cspx",
    "FTSE100": "vuke",
}


def benchmark_label_short(key: BenchmarkKey) -> str:
    return _LABEL_SHORT[key]


def benchmark_ticker_series(key: BenchmarkKey) -> tuple[str, str]:
    """(yahoo ticker, Yahoo quote currency for FX — GBp ETFs are normalised to GBP)."""
    return _YAHOO_ETF_BY_KEY[key]


def _utc_day(ts: pd.Timestamp | object) -> pd.Timestamp:
    return pd.Timestamp(ts).tz_convert("UTC").normalize()


def _external_cash_flow_events(transactions: pd.DataFrame) -> pd.DataFrame:
    tx = transactions[transactions["category"].isin(("cash_in", "cash_out"))].copy()
    if tx.empty:
        return pd.DataFrame(columns=["timestamp", "amount_gbp"])
    return tx.sort_values("timestamp", kind="stable")[["timestamp", "amount_gbp"]]


def _unit_price_gbp_on_grid(
    grid: pd.DatetimeIndex,
    yahoo_ticker: str,
    quote_currency_upper: str,
    *,
    price_provider: CachedPriceProvider,
    fx_provider: FXProvider,
    settings: Settings,
    freq: Frequency,
) -> pd.Series:
    start_dt = grid[0].to_pydatetime()
    end_dt = grid[-1].to_pydatetime()

    bars = price_provider.get_history(yahoo_ticker, start_dt, end_dt, freq=freq)
    if bars.empty:
        return pd.Series(float("nan"), index=grid, name="benchmark_gbp_per_unit")

    native = bars["close"].astype(float).reindex(grid.union(bars.index)).ffill().bfill().reindex(grid)

    bc = quote_currency_upper.upper()
    if bc in ("GBP", settings.base_currency):
        px = native
    else:
        fx = fx_provider.get_rate_series(bc, start_dt, end_dt, freq=freq)
        fx = fx.reindex(grid.union(fx.index)).ffill().bfill().reindex(grid).astype(float)
        px = native.astype(float) * fx

    px.name = "benchmark_gbp_per_unit"
    return px.astype(float)


def deposit_tranche_return(
    deposit_gbp: float, price_then_gbp: float, price_now_gbp: float
) -> tuple[float, float, float]:
    """Return ``(value_now_gbp, gain_gbp, gain_pct)`` for one buy at ``price_then`` held to ``price_now``."""
    if (
        deposit_gbp <= 0
        or pd.isna(price_then_gbp)
        or price_then_gbp <= 0
        or pd.isna(price_now_gbp)
        or price_now_gbp <= 0
    ):
        return (float("nan"), float("nan"), float("nan"))
    value_now = deposit_gbp * (price_now_gbp / price_then_gbp)
    gain = value_now - deposit_gbp
    return (value_now, gain, gain / deposit_gbp)


def _price_for_event(px_gbp: pd.Series, grid: pd.DatetimeIndex, ts: pd.Timestamp) -> float:
    """Nearest grid GBP price on / before the UTC calendar day of `ts`."""
    day_cut = _utc_day(ts)
    grid_idx = grid[grid.normalize() <= day_cut]
    if grid_idx.empty:
        return float(px_gbp.dropna().iloc[0])
    pivot = grid_idx[-1]
    v = float(px_gbp.loc[pivot])
    if pd.notna(v) and v > 0:
        return v
    fallback = px_gbp.loc[:pivot].dropna()
    return float(fallback.iloc[-1]) if not fallback.empty else float("nan")


def _simulate_units_and_value(
    events: pd.DataFrame,
    grid: pd.DatetimeIndex,
    px_gbp: pd.Series,
    *,
    clamp_negative_qty_to_zero: bool = True,
) -> pd.Series:
    """Return hypothetical portfolio value in GBP for each valuation grid row.

    Units change only when a cash-flow event settles on/prior calendar day boundary.
    Withdrawals subtract units at the price used for valuation that day.

    Rows before ``grid[0]`` consume the snapshot price at ``grid[0]`` so early
    deposits are not silently dropped.

    Negative synthetic quantities (withdrawals larger than plausible at bad prices)
    are clamped to zero when requested.
    """
    if grid.empty:
        return pd.Series(name="benchmark_gbp")

    anchor_px = px_gbp.reindex(grid).ffill().bfill()

    qty = 0.0

    events = (
        events.copy()
        if not events.empty
        else pd.DataFrame(columns=["timestamp", "amount_gbp"])
    )
    events["_day"] = events["timestamp"].map(_utc_day)
    pending = (
        events[events["_day"] < _utc_day(grid[0])]
        .sort_values("timestamp", kind="stable")
        .reset_index(drop=True)
    )
    pivot0 = anchor_px.iloc[0]
    for _, er in pending.iterrows():
        p_evt = pivot0 if (pd.notna(pivot0) and pivot0 > 0) else _price_for_event(px_gbp, grid, er["timestamp"])
        if pd.isna(p_evt) or p_evt <= 0:
            continue
        qty += float(er["amount_gbp"]) / p_evt
        if clamp_negative_qty_to_zero and qty < 0:
            qty = 0.0

    day_events = (
        events[events["_day"] >= _utc_day(grid[0])]
        .sort_values("timestamp", kind="stable")
        .reset_index(drop=True)
    )
    j = 0
    n_ev = len(day_events)

    vals = pd.Series(index=grid, dtype=float, name="benchmark_gbp")

    for dt in grid:
        d_norm = dt.normalize()

        while j < n_ev and day_events["_day"].iat[j] <= d_norm:
            p_evt = _price_for_event(px_gbp, grid, pd.Timestamp(day_events["timestamp"].iat[j]))
            if pd.notna(p_evt) and p_evt > 0:
                qty += float(day_events["amount_gbp"].iat[j]) / p_evt
                if clamp_negative_qty_to_zero and qty < 0:
                    qty = 0.0
            j += 1

        px = anchor_px.loc[dt]
        if qty == 0.0:
            loc_v = 0.0
        elif pd.notna(px) and px > 0:
            loc_v = qty * float(px)
        else:
            loc_v = float("nan")

        vals.loc[dt] = loc_v

    vals = vals.astype(float).ffill()
    return vals


@dataclass(frozen=True)
class BenchmarkCompareResult:
    """Hypothetical buy/hold ETF vs IG account totals on the valuation grid."""

    grid: pd.DatetimeIndex
    actual_total_gbp: pd.Series
    benchmark_total_gbp: pd.Series
    excess_gbp: pd.Series

    ticker: str
    native_currency: str
    benchmark_key: BenchmarkKey


def benchmark_compare(
    *,
    transactions: pd.DataFrame,
    valuation: ValuationResult,
    benchmark_key: BenchmarkKey = "SPX",
    freq: Frequency = "1d",
    price_provider: CachedPriceProvider | None = None,
    fx_provider: FXProvider | None = None,
    settings: Settings | None = None,
) -> BenchmarkCompareResult:
    """Passive benchmark: allocate every external GBP cash flow same-day ETF units.

    **SPX** uses **CSPX.L** (USD, iShares S&P 500 UCITS on LSE) with GBP conversion via Yahoo ``GBPUSD=X``.

    **FTSE100** uses **VUKE.L** (London-listed FTSE ~100 ETF, quoted in GBP / GBp-normalised GBP).
    """
    settings = settings or Settings()
    price_provider = price_provider or CachedPriceProvider(YFinanceProvider(), settings=settings)
    fx_provider = fx_provider or FXProvider(settings=settings)

    yahoo_sym, quoted_ccy = benchmark_ticker_series(benchmark_key)
    grid = valuation.grid

    px_gbp = _unit_price_gbp_on_grid(
        grid,
        yahoo_sym,
        quoted_ccy,
        price_provider=price_provider,
        fx_provider=fx_provider,
        settings=settings,
        freq=freq,
    )

    events = _external_cash_flow_events(transactions)

    bench_vals = _simulate_units_and_value(events, grid, px_gbp)

    actual = valuation.total_gbp.astype(float)

    aligned_bench_clean = bench_vals.astype(float).ffill()

    excess = actual - aligned_bench_clean
    excess.name = "excess_gbp"

    return BenchmarkCompareResult(
        grid=grid,
        actual_total_gbp=actual,
        benchmark_total_gbp=aligned_bench_clean,
        excess_gbp=excess,
        ticker=yahoo_sym,
        native_currency=quoted_ccy,
        benchmark_key=benchmark_key,
    )


def benchmark_compare_both(
    *,
    transactions: pd.DataFrame,
    valuation: ValuationResult,
    freq: Frequency = "1d",
    price_provider: CachedPriceProvider | None = None,
    fx_provider: FXProvider | None = None,
    settings: Settings | None = None,
) -> tuple[BenchmarkCompareResult, BenchmarkCompareResult]:
    """Run CSPX.L (S&P 500) and FTSE-100 proxy benchmarks with one shared price/FX cache."""
    settings = settings or Settings()
    pp = price_provider or CachedPriceProvider(YFinanceProvider(), settings=settings)
    fx = fx_provider or FXProvider(settings=settings)
    return (
        benchmark_compare(
            transactions=transactions,
            valuation=valuation,
            benchmark_key="SPX",
            freq=freq,
            price_provider=pp,
            fx_provider=fx,
            settings=settings,
        ),
        benchmark_compare(
            transactions=transactions,
            valuation=valuation,
            benchmark_key="FTSE100",
            freq=freq,
            price_provider=pp,
            fx_provider=fx,
            settings=settings,
        ),
    )


def cash_deposit_tranche_table(
    *,
    transactions: pd.DataFrame,
    valuation: ValuationResult,
    benchmark_keys: Sequence[BenchmarkKey] = ("SPX",),
    freq: Frequency = "1d",
    price_provider: CachedPriceProvider | None = None,
    fx_provider: FXProvider | None = None,
    settings: Settings | None = None,
    summary_max_chars: int = 48,
) -> pd.DataFrame:
    """Per **positive cash_in** row: value today if that deposit bought the ETF at day's close.

    Return is **deposit * (price_now / price_then)** in GBP for each benchmark — the same
    rule as the headline passive simulation. Percent is **(now / then) - 1** (all deposits
    on the same calendar day share the same % for a given ETF).

    Columns:
        ``deposit_utc``, ``summary``, ``deposit_gbp``,
        plus one column triple per benchmark key (default **CSPX.L** only). Pass e.g.
        ``benchmark_keys=("SPX", "FTSE100")`` to include ``vuke_*`` columns too.
    """
    settings = settings or Settings()
    pp = price_provider or CachedPriceProvider(YFinanceProvider(), settings=settings)
    fx = fx_provider or FXProvider(settings=settings)

    grid = valuation.grid
    if grid.empty:
        return pd.DataFrame()

    deps = transactions[
        (transactions["category"] == "cash_in") & (transactions["amount_gbp"] > 0)
    ].copy()
    if deps.empty:
        return pd.DataFrame()

    deps = deps.sort_values("timestamp", kind="stable").reset_index(drop=True)

    px_by_key: dict[BenchmarkKey, pd.Series] = {}
    for key in benchmark_keys:
        yh, ccy = benchmark_ticker_series(key)
        px_by_key[key] = _unit_price_gbp_on_grid(
            grid,
            yh,
            ccy,
            price_provider=pp,
            fx_provider=fx,
            settings=settings,
            freq=freq,
        )

    price_anchor = {k: float(s.reindex(grid).ffill().iloc[-1]) for k, s in px_by_key.items()}

    rows: list[dict] = []
    for _, row in deps.iterrows():
        ts = row["timestamp"]
        amt = float(row["amount_gbp"])
        sm = str(row.get("summary", "") or "").replace("\n", " ")
        if len(sm) > summary_max_chars:
            sm = sm[: summary_max_chars - 1] + "…"

        out: dict = {
            "deposit_utc": pd.Timestamp(ts).tz_convert("UTC"),
            "summary": sm,
            "deposit_gbp": amt,
        }
        for key in benchmark_keys:
            px = px_by_key[key]
            p_then = _price_for_event(px, grid, ts)
            p_now = price_anchor[key]
            v_now, g_gbp, g_pct = deposit_tranche_return(amt, p_then, p_now)
            prefix = _TRANCHE_COL_PREFIX[key]
            out[f"{prefix}_now_gbp"] = v_now
            out[f"{prefix}_gain_gbp"] = g_gbp
            out[f"{prefix}_gain_pct"] = g_pct

        rows.append(out)

    return pd.DataFrame(rows)
