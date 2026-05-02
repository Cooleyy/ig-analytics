"""Confirm yfinance works for one US ticker, one UK ETF, and the GBPUSD FX pair."""
from __future__ import annotations

import yfinance as yf

tickers = ["INTC", "ISF.L", "GBPUSD=X"]

print("=== DAILY (last 5 trading days) ===")
df = yf.download(tickers, period="5d", interval="1d", auto_adjust=True, progress=False)
print(df["Close"].tail())

print("\n=== HOURLY (last 5 days) ===")
df = yf.download(tickers, period="5d", interval="1h", auto_adjust=True, progress=False)
print(df["Close"].tail())

print("\n=== 1-MINUTE (today only, INTC) ===")
df = yf.download("INTC", period="1d", interval="1m", auto_adjust=True, progress=False)
print(df["Close"].tail())

print("\n=== INTC fast_info (should be near $99.56 from your screenshot) ===")
info = yf.Ticker("INTC").fast_info
print(f"last_price = {info.get('last_price')}")
print(f"currency   = {info.get('currency')}")
