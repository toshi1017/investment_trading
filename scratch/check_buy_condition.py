import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal, SUPPORTED_PAIRS

sys.stdout.reconfigure(encoding='utf-8')

symbol = 'AUD/JPY'
df = fetch_pair_data(symbol, timeframe='1h', limit=100)
df = compute_indicators(df)

df_4h = fetch_pair_data(symbol, timeframe='4h', limit=50)
df_4h = compute_indicators(df_4h)

print(f"Latest AUD/JPY bars:")
print(f"Total bars: {len(df)}")
print(f"Latest timestamp: {df.index[-1]}")

print("\n=== HOURLY BARS DURING THE RALLY (From 2026-09-30 20:00 UTC onwards) ===")
for i in range(len(df)):
    t = str(df.index[i])
    if '2026-09-30 20:00' in t or '2026-09-30 21:00' in t or '2026-09-30 22:00' in t or '2026-09-30 23:00' in t or '2026-10-01' in t:
        sub_1h = df.iloc[:i+1]
        sig = analyze_low_risk_signal(sub_1h, symbol)
        
        row = df.iloc[i]
        c_closed = df.iloc[i-1] if i > 0 else row # closed bar when sub_1h is length i+1
        
        jst_time = pd.to_datetime(t).tz_convert('Asia/Tokyo').strftime('%m/%d %H:%M')
        
        # Check buy conditions explicitly
        c_close = float(c_closed['Close'])
        ema_20 = float(c_closed['ema_20'])
        ema_50 = float(c_closed['ema_50'])
        ema_200 = float(c_closed['ema_200']) if not pd.isna(c_closed['ema_200']) else c_close
        ema_slope = float(c_closed['ema_50_slope']) if not pd.isna(c_closed['ema_50_slope']) else 0.0
        
        macd = float(c_closed['macd_line'])
        macd_sig = float(c_closed['macd_signal'])
        prev_macd = float(df.iloc[i-2]['macd_line']) if i > 1 else macd
        prev_sig = float(df.iloc[i-2]['macd_signal']) if i > 1 else macd_sig
        
        rsi = float(c_closed['rsi'])
        adx = float(c_closed['adx'])
        
        ema_aligned_bull = (ema_20 >= ema_50)
        is_uptrend = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (ema_slope >= -0.01) and ema_aligned_bull
        macd_gc = (prev_macd <= prev_sig) and (macd > macd_sig)
        macd_above = (macd > macd_sig)
        rsi_buy = (40.0 <= rsi <= 62.0)
        
        print(f"\n[{t}] (JST {jst_time}) -> Forming Open:{row['Open']:.3f}, Close:{row['Close']:.3f}")
        print(f"  Closed Bar: {c_closed.name} | Close:{c_close:.3f}")
        print(f"  EMA20:{ema_20:.3f}, EMA50:{ema_50:.3f}, EMA200:{ema_200:.3f} -> EMA20>=EMA50: {ema_aligned_bull}, is_uptrend: {is_uptrend}")
        print(f"  EMA50_Slope: {ema_slope:+.4f}")
        print(f"  MACD:{macd:.4f}, Signal:{macd_sig:.4f} -> GC: {macd_gc}, MACD>Sig: {macd_above}")
        print(f"  RSI: {rsi:.1f} (40-62: {rsi_buy}), ADX: {adx:.1f}")
        print(f"  >>> Evaluated Signal: {sig['action']} ({sig['action_jp']})")
        print(f"  >>> Reasons: {sig['reasons']}")
