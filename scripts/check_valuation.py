"""Run the valuation engine end-to-end and verify against the screenshot.

Expected (from screenshots taken on the day of CSV export):
    Total Account Value : £166,730.90
    Positions value     : £150,400.78
    Funds (cash)        : £16,330.12
    P/L                 : £54,148.34
"""
from __future__ import annotations

import pandas as pd

from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions
from ig_analytics.portfolio.valuation import value_over_time

EXPECTED_TOTAL = 166_730.90
EXPECTED_POSITIONS = 150_400.78
EXPECTED_CASH = 16_330.12

tx = parse_transactions()
tr = parse_trades()

print("=== Daily valuation ===")
result = value_over_time(tx, tr, freq="1d")

today_total = float(result.total_gbp.iloc[-1])
today_cash = float(result.cash_gbp.iloc[-1])
today_holdings = float(result.holdings_gbp.iloc[-1].sum())

print(f"Total value (today)   : £{today_total:>12,.2f}   (expected £{EXPECTED_TOTAL:,.2f})")
print(f"  cash                : £{today_cash:>12,.2f}   (expected £{EXPECTED_CASH:,.2f})")
print(f"  holdings            : £{today_holdings:>12,.2f}   (expected £{EXPECTED_POSITIONS:,.2f})")

diff = today_total - EXPECTED_TOTAL
pct = 100 * diff / EXPECTED_TOTAL
print(f"\nDifference vs screenshot: £{diff:+,.2f} ({pct:+.2f}%)")

print("\n=== Per-position breakdown (today) ===")
last_holdings = result.holdings_gbp.iloc[-1].sort_values(ascending=False)
last_qty = result.quantity.iloc[-1]
last_px = result.prices_native.iloc[-1]
hdr = f"{'ticker':<10} {'qty':>10} {'price_native':>14} {'value_gbp':>14}"
print(hdr)
print("-" * len(hdr))
for ticker, value in last_holdings.items():
    if abs(value) < 1.0:
        continue
    print(f"{ticker:<10} {last_qty[ticker]:>10.0f} {last_px[ticker]:>14.4f} {value:>14,.2f}")

print(f"\nGrid: {result.grid[0]} -> {result.grid[-1]}  ({len(result.grid)} days)")
print(f"Total starting value: £{result.total_gbp.iloc[0]:,.2f}")

# Sanity: peak / trough
print(f"Peak value:  £{result.total_gbp.max():,.2f} on {result.total_gbp.idxmax()}")
print(f"Min value:   £{result.total_gbp.min():,.2f} on {result.total_gbp.idxmin()}")
