import os, sys
sys.path.append(os.getcwd())
import yfinance as yf
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal

df = fetch_pair_data('AUD/JPY', timeframe='1h', limit=100)
df = compute_indicators(df)

print(f"Total rows: {len(df)}")
for i in range(len(df)-12, len(df)):
    row = df.iloc[i]
    t = df.index[i]
    # evaluate signal up to this bar (mimicking background_scanner which passes df)
    # Note: background_scanner fetches df with limit=70, computes indicators, and calls analyze_low_risk_signal(df, symbol)
    sig = analyze_low_risk_signal(df.iloc[:i+1], 'AUD/JPY')
    t_jst = t.tz_convert('Asia/Tokyo') if hasattr(t, 'tz_convert') else t
    print(f"Index: {i} | Time JST: {t_jst} | Action: {sig['action']} | Conf: {sig['confidence']}% | Price: {row['Close']:.3f} | MACD: {row['macd_line']:.4f}, Sig: {row['macd_signal']:.4f}, Hist: {row['macd_hist']:.4f}, RSI: {row['rsi']:.1f}, ADX: {row['adx']:.1f}")
    if sig['action'] in ['SELL', 'STRONG_SELL']:
        print("  Reasons:", sig['reasons'])
        print("  Trade Plan:", sig['trade_plan'])
