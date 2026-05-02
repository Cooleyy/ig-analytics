"""Sanity-check parser outputs against the totals we expect from the CSVs."""
from __future__ import annotations

from ig_analytics.parsers.activity import epic_to_market_name, parse_activity
from ig_analytics.parsers.trades import parse_trades
from ig_analytics.parsers.transactions import parse_transactions

print("=== Transactions ===")
tx = parse_transactions()
print(f"rows: {len(tx)}")
print(f"date range: {tx['timestamp'].min()} -> {tx['timestamp'].max()}")
print("\nby category:")
print(tx.groupby("category", observed=True)["amount_gbp"].agg(["count", "sum"]).round(2))

print("\n=== Trades ===")
tr = parse_trades()
print(f"rows: {len(tr)}")
print(f"date range: {tr['timestamp'].min()} -> {tr['timestamp'].max()}")
print("\nunique markets:")
for m in sorted(tr["market_name"].unique()):
    print(f"  {m!r}")

print("\n=== Activity (epic map) ===")
act = parse_activity()
m = epic_to_market_name(act)
print(f"epic mapping count: {len(m)}")
for epic, name in sorted(m.items()):
    print(f"  {epic} -> {name}")
