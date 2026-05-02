"""Probe each UK-listed ticker for its actual quote currency reported by Yahoo."""
import yfinance as yf

tickers = ["ISF.L", "CUKX.L", "IEUX.L", "CSPX.L", "VFEM.L", "HEAL.L", "EZJ.L"]
for t in tickers:
    info = yf.Ticker(t).fast_info
    print(f"{t:<10} currency={info.get('currency')!s:<6}  last={info.get('last_price')}")
