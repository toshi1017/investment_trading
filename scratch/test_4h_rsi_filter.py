import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal

sys.stdout.reconfigure(encoding='utf-8')

# Let's inspect AUD/JPY at 2026-09-30 14:00 UTC with 4h RSI
df_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=200)
df_1h = compute_indicators(df_1h)

df_4h = fetch_pair_data('AUD/JPY', timeframe='4h', limit=100)
df_4h = compute_indicators(df_4h)

target_utc = "2026-09-30 14:00:00+00:00"

print("--- AUD/JPY 4H BARS AROUND 2026-09-30 ---")
for idx, row in df_4h.iterrows():
    if '2026-09-30' in str(idx) or '2026-10-01' in str(idx):
        print(f"4H Bar [{idx}] Close:{row['Close']:.3f} | RSI:{row['rsi']:.1f}")

# Check 4H bar covering 2026-09-30 14:00 UTC
# 4H bars are typically 00:00, 04:00, 08:00, 12:00, 16:00, 20:00
# At 14:00, the last completed 4H bar was 08:00 (ended 12:00), or 12:00 was forming (ends 16:00)
# Last closed 4h bar before 14:00 is 08:00:00 (which closed at 12:00:00)
row_4h_closed = df_4h.loc[df_4h.index <= pd.to_datetime('2026-09-30 12:00:00+00:00')].iloc[-1]
print(f"\nMost recent 4H closed bar before/at 14:00: {row_4h_closed.name}")
print(f"4H RSI: {row_4h_closed['rsi']:.1f}")
