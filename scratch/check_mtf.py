import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators

sys.stdout.reconfigure(encoding='utf-8')

# Check 4h and 1d data for AUD/JPY
df_4h = fetch_pair_data('AUD/JPY', timeframe='4h', limit=50)
df_4h = compute_indicators(df_4h)

df_1d = fetch_pair_data('AUD/JPY', timeframe='1d', limit=50)
df_1d = compute_indicators(df_1d)

print("=== 4H TIMEFRAME (Latest 5 bars) ===")
for idx, row in df_4h.iloc[-5:].iterrows():
    print(f"{idx} | C:{row['Close']:.3f} | EMA20:{row['ema_20']:.3f} EMA50:{row['ema_50']:.3f} EMA200:{row['ema_200']:.3f} | RSI:{row['rsi']:.1f} MACD:{row['macd_line']:.4f}")

print("\n=== 1D TIMEFRAME (Latest 5 bars) ===")
for idx, row in df_1d.iloc[-5:].iterrows():
    print(f"{idx} | C:{row['Close']:.3f} | EMA20:{row['ema_20']:.3f} EMA50:{row['ema_50']:.3f} EMA200:{row['ema_200']:.3f} | RSI:{row['rsi']:.1f} MACD:{row['macd_line']:.4f}")
