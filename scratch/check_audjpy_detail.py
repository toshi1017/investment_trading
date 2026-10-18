import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal, SUPPORTED_PAIRS

symbol = 'AUD/JPY'
df = fetch_pair_data(symbol, timeframe='1h', limit=200)
df = compute_indicators(df)

# Print with UTF-8
sys.stdout.reconfigure(encoding='utf-8')

print(f"Total bars fetched: {len(df)}")

entry_price = 109.31400299072266
sl_price = 109.774
tp_price = 108.624

target_utc = "2026-09-30 14:00:00+00:00"

print("\n=== DETAILED ANALYSIS AT SIGNAL TRIGGER ===")
for i in range(len(df)):
    if str(df.index[i]) == target_utc:
        # Check sub_df up to this bar, but remember analyze_low_risk_signal looks at closed bars!
        # In trading_engine.py:
        # closed_row = df.iloc[-2]  (the completed bar!)
        # price = df['Close'].iloc[-1]
        
        # When sub_df has length i+1, closed_row is index i-1 (13:00) and current is index i (14:00)
        # OR was 14:00 already closed at 14:00?
        # Let's check both i+1 and i+2!
        sub_df1 = df.iloc[:i+1] # 14:00 is iloc[-1] (current forming bar), 13:00 is iloc[-2] (closed)
        sub_df2 = df.iloc[:i+2] # 15:00 is iloc[-1], 14:00 is iloc[-2] (closed)
        
        sig1 = analyze_low_risk_signal(sub_df1, symbol)
        sig2 = analyze_low_risk_signal(sub_df2, symbol)
        
        print(f"--- If 14:00 was current forming bar (closed was 13:00): ---")
        print(f"Action: {sig1['action']} ({sig1['action_jp']})")
        print(f"Reasons: {sig1['reasons']}")
        
        print(f"\n--- If 14:00 was closed bar: ---")
        print(f"Action: {sig2['action']} ({sig2['action_jp']})")
        print(f"Reasons: {sig2['reasons']}")
        
        row_13 = df.iloc[i-1]
        row_14 = df.iloc[i]
        print(f"\n13:00 Bar -> O:{row_13['Open']:.3f} H:{row_13['High']:.3f} L:{row_13['Low']:.3f} C:{row_13['Close']:.3f}")
        print(f"  EMA20:{row_13['ema_20']:.3f}, EMA50:{row_13['ema_50']:.3f}, EMA200:{row_13['ema_200']:.3f}")
        print(f"  MACD:{row_13['macd_line']:.4f}, Signal:{row_13['macd_signal']:.4f}, Hist:{row_13['macd_hist']:.4f}")
        print(f"  RSI:{row_13['rsi']:.1f}, ADX:{row_13['adx']:.1f}")

        print(f"\n14:00 Bar -> O:{row_14['Open']:.3f} H:{row_14['High']:.3f} L:{row_14['Low']:.3f} C:{row_14['Close']:.3f}")
        print(f"  EMA20:{row_14['ema_20']:.3f}, EMA50:{row_14['ema_50']:.3f}, EMA200:{row_14['ema_200']:.3f}")
        print(f"  MACD:{row_14['macd_line']:.4f}, Signal:{row_14['macd_signal']:.4f}, Hist:{row_14['macd_hist']:.4f}")
        print(f"  RSI:{row_14['rsi']:.1f}, ADX:{row_14['adx']:.1f}")
        break

print("\n=== POST-SIGNAL PRICE ACTION & TIMELINE ===")
triggered = False
sl_hit = False
tp_hit = False

for i in range(len(df)):
    t = str(df.index[i])
    row = df.iloc[i]
    if t == target_utc:
        triggered = True
        print(f"-> Signal at {t} (JST: {pd.to_datetime(t).tz_convert('Asia/Tokyo').strftime('%Y-%m-%d %H:%M')})")
        continue
    if triggered:
        jst_time = pd.to_datetime(t).tz_convert('Asia/Tokyo').strftime('%Y-%m-%d %H:%M')
        high = row['High']
        low = row['Low']
        close = row['Close']
        pnl = (entry_price - close) / 0.01
        
        status = ""
        if high >= sl_price and not sl_hit:
            sl_hit = True
            status = f" [SL HIT: High {high:.3f} >= {sl_price:.3f}]"
        elif low <= tp_price and not tp_hit:
            tp_hit = True
            status = f" [TP HIT: Low {low:.3f} <= {tp_price:.3f}]"
            
        print(f"{t} (JST {jst_time}) | O:{row['Open']:.3f} H:{high:.3f} L:{low:.3f} C:{close:.3f} | PnL: {pnl:+.1f} pips{status}")
