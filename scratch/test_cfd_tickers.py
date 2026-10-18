import yfinance as yf
import pandas as pd
import sys

# Test candidate CFD tickers on Yahoo Finance for 1h timeframe
candidates = {
    'GOLD (金スポット/先物)': 'GC=F',
    'SILVER (銀先物)': 'SI=F',
    'OIL (WTI原油先物)': 'CL=F',
    'US500 (S&P500先物)': 'ES=F',
    'US100 (ナスダック100先物)': 'NQ=F',
    'US30 (NYダウ先物)': 'YM=F',
    'JP225 (日経225先物)': 'NK=F',
    'BRENT (ブレント原油)': 'BZ=F',
    'COPPER (銅先物)': 'HG=F'
}

print("Testing candidate CFD tickers on Yahoo Finance (1h and 4h)...")
available = {}
for name, ticker in candidates.items():
    try:
        t = yf.Ticker(ticker)
        df_1h = t.history(period='60d', interval='1h')
        df_4h = t.history(period='60d', interval='1h') # 4h can be derived or fetched with interval='1h'
        if len(df_1h) > 50:
            print(f"  [OK] {name} ({ticker}): {len(df_1h)} bars (Latest: {df_1h.index[-1]}, Close: {df_1h['Close'].iloc[-1]:.2f})")
            available[name] = ticker
        else:
            print(f"  [LOW DATA] {name} ({ticker}): only {len(df_1h)} bars")
    except Exception as e:
        print(f"  [FAILED] {name} ({ticker}): {e}")
