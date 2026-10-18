import yfinance as yf

for ticker in ['^N225', 'NIY=F', 'XAUUSD=X', 'CL=F', 'GC=F', 'NQ=F', 'ES=F', 'YM=F', 'NG=F']:
    try:
        t = yf.Ticker(ticker)
        df = t.history(period='60d', interval='1h')
        print(f"[{ticker}]: {len(df)} bars (Close: {df['Close'].iloc[-1]:.2f})")
    except Exception as e:
        print(f"[{ticker}]: Error {e}")
