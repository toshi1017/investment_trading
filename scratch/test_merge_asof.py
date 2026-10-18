import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators

sys.stdout.reconfigure(encoding='utf-8')

df_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=50)
df_1h = compute_indicators(df_1h)

df_4h = fetch_pair_data('AUD/JPY', timeframe='4h', limit=50)
df_4h = compute_indicators(df_4h)

df_4h_closed = df_4h[['rsi']].copy()
df_4h_closed['closed_at'] = df_4h.index + pd.Timedelta(hours=4)
df_4h_closed['closed_at'] = df_4h_closed['closed_at'].astype(df_1h.index.dtype)
df_4h_closed = df_4h_closed.rename(columns={'rsi': 'rsi_4h'})
df_4h_closed = df_4h_closed.sort_values('closed_at')

df_1h_sorted = df_1h.sort_index()

merged = pd.merge_asof(
    df_1h_sorted,
    df_4h_closed,
    left_index=True,
    right_on='closed_at',
    direction='backward'
)
merged.index = df_1h_sorted.index

print("Merged 1H with 4H closed RSI:")
for idx, row in merged.iloc[-10:].iterrows():
    print(f"[{idx}] 1H Close:{row['Close']:.3f} | 1H RSI:{row['rsi']:.1f} | 4H Closed RSI:{row['rsi_4h']:.1f} (from 4H closed at {row['closed_at']})")
