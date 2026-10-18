import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal

sys.stdout.reconfigure(encoding='utf-8')

# Let's test the exact closed bar that triggered yesterday's notification (bar 14:00 closed)
df_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=200)
df_1h = compute_indicators(df_1h)

df_4h = fetch_pair_data('AUD/JPY', timeframe='4h', limit=100)
df_4h = compute_indicators(df_4h)

target_utc = "2026-09-30 14:00:00+00:00"
for i in range(len(df_1h)):
    if str(df_1h.index[i]) == target_utc:
        # If 14:00 was the closed bar (i.e. df length was i+2, 15:00 was forming)
        sub_1h = df_1h.iloc[:i+2]
        
        # 4H data up to 15:00 (last closed was 12:00)
        sub_4h = df_4h.loc[df_4h.index <= pd.to_datetime('2026-09-30 12:00:00+00:00')]
        
        sig = analyze_low_risk_signal(sub_1h, 'AUD/JPY', df_4h=sub_4h)
        print(f"When 14:00 was closed bar:")
        print(f"  Action: {sig['action']} ({sig['action_jp']})")
        print(f"  Confidence: {sig['confidence']}%")
        print(f"  1H RSI: {sig['indicators']['rsi']}, 4H RSI: {sig['indicators']['rsi_4h']}")
        print("  Reasons:")
        for r in sig['reasons']:
            print(f"    - {r}")
        break
