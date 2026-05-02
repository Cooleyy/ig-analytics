"""Find which Yahoo ticker matches IG's 'FTSE 100 UCITS ETF' (price ~£95.92)."""
import ig_analytics.prices.yfinance_provider  # noqa: F401  (sets yfinance cache dir)
import yfinance as yf

candidates = [
    "CUKX.L", "VUKE.L", "HUKX.L", "ISF.L", "UB03.L", "FTAL.L", "F100.L",
    "CSF1.L", "FTAD.L", "L100.L", "OSB1.L", "VUKG.L", "^FTSE",
]
for t in candidates:
    try:
        df = yf.download(t, period="5d", interval="1d", auto_adjust=False, progress=False)
        if df is not None and not df.empty:
            close = df["Close"].iloc[-1]
            close_val = float(close.iloc[0]) if hasattr(close, "iloc") else float(close)
            ccy = yf.Ticker(t).fast_info.get("currency", "?")
            normalized = close_val / 100 if ccy == "GBp" else close_val
            print(f"{t:<10} ccy={ccy:<5} raw_close={close_val:>12,.2f}  normalized=£{normalized:>10,.2f}")
        else:
            print(f"{t:<10} (no data)")
    except Exception as e:
        print(f"{t:<10} ERROR: {e}")
