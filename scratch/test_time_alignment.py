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

print("4H index sample:")
for t in df_4h.index[-5:]:
    print(t)

print("\n1H index sample:")
for t in df_1h.index[-5:]:
    print(t)
