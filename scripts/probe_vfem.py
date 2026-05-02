"""IG VFEM is at £68.91; CUKX-style discrepancy?"""
import ig_analytics.prices.yfinance_provider  # noqa: F401
import yfinance as yf

candidates = ["VFEM.L", "VFEM.IL", "VFEA.L", "VWO", "EIMI.L", "EMIM.L", "EEM"]
for t in candidates:
    try:
        df = yf.download(t, period="5d", interval="1d", auto_adjust=False, progress=False)
        if df is not None and not df.empty:
            close = df["Close"].iloc[-1]
            close_val = float(close.iloc[0]) if hasattr(close, "iloc") else float(close)
            ccy = yf.Ticker(t).fast_info.get("currency", "?")
            normalized = close_val / 100 if ccy == "GBp" else close_val
            print(f"{t:<10} ccy={ccy:<5} raw={close_val:>12,.2f}  norm={normalized:>10,.2f}")
        else:
            print(f"{t:<10} (no data)")
    except Exception as e:
        print(f"{t:<10} ERROR: {e}")
