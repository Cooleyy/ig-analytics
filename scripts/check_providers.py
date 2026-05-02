"""Verify YFinanceProvider, cache, and FXProvider end-to-end."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ig_analytics.fx.provider import FXProvider
from ig_analytics.prices.cached import CachedPriceProvider
from ig_analytics.prices.yfinance_provider import YFinanceProvider

end = datetime.now(UTC)
start = end - timedelta(days=30)

prov = CachedPriceProvider(YFinanceProvider())

for sym in ["INTC", "ISF.L"]:
    df = prov.get_history(sym, start, end, freq="1d")
    print(f"{sym}: {len(df)} daily bars; last close = {df['close'].iloc[-1]:.4f}")

fx = FXProvider()
usdgbp = fx.get_rate_series("USD", start, end, freq="1d")
print(f"USD->GBP: {len(usdgbp)} bars; latest = {usdgbp.iloc[-1]:.6f}")
print(f"GBP->GBP identity: {fx.get_rate_series('GBP', start, end).iloc[-1]:.4f}")
