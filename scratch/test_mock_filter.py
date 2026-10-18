import sys
import os
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import analyze_low_risk_signal, fetch_pair_data, compute_indicators

sys.stdout.reconfigure(encoding='utf-8')

df_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=70)
df_1h = compute_indicators(df_1h)

# Configure iloc[-2] (the closed bar!)
df_buy = df_1h.copy()
idx_closed = df_buy.index[-2]
idx_prev = df_buy.index[-3]
idx_live = df_buy.index[-1]

df_buy.loc[idx_closed, 'adx'] = 30.0
df_buy.loc[idx_closed, 'ema_20'] = 105.0
df_buy.loc[idx_closed, 'ema_50'] = 101.0
df_buy.loc[idx_closed, 'ema_200'] = 100.0
df_buy.loc[idx_closed, 'ema_50_slope'] = 0.05
df_buy.loc[idx_closed, 'Close'] = 106.0
df_buy.loc[idx_closed, 'rsi'] = 50.0

# Fresh Golden Cross: prev_macd <= prev_sig, macd > macd_sig
df_buy.loc[idx_prev, 'macd_line'] = -0.05
df_buy.loc[idx_prev, 'macd_signal'] = 0.00
df_buy.loc[idx_prev, 'macd_hist'] = -0.05

df_buy.loc[idx_closed, 'macd_line'] = 0.05
df_buy.loc[idx_closed, 'macd_signal'] = 0.00
df_buy.loc[idx_closed, 'macd_hist'] = 0.05

# 1. 4H RSI Overbought (75.0) -> Should be BLOCKED
df_4h_overbought = df_1h.copy()
df_4h_overbought['rsi'] = 75.0

res1 = analyze_low_risk_signal(df_buy, 'AUD/JPY', df_4h=df_4h_overbought)
print("--- 1. BUY WITH 4H RSI = 75.0 ---")
print(f"Action: {res1['action']} ({res1['action_jp']})")
print(f"Confidence: {res1['confidence']}%")
for r in res1['reasons']:
    print(f"  - {r}")

# 2. 4H RSI Normal (50.0) -> Should PASS (STRONG_BUY)
df_4h_normal = df_1h.copy()
df_4h_normal['rsi'] = 50.0

res2 = analyze_low_risk_signal(df_buy, 'AUD/JPY', df_4h=df_4h_normal)
print("\n--- 2. BUY WITH 4H RSI = 50.0 ---")
print(f"Action: {res2['action']} ({res2['action_jp']})")
print(f"Confidence: {res2['confidence']}%")
for r in res2['reasons']:
    print(f"  - {r}")

# 3. 4H RSI Oversold (25.0) on SELL setup -> Should be BLOCKED
df_sell = df_1h.copy()
df_sell.loc[idx_closed, 'adx'] = 30.0
df_sell.loc[idx_closed, 'ema_20'] = 98.0
df_sell.loc[idx_closed, 'ema_50'] = 101.0
df_sell.loc[idx_closed, 'ema_200'] = 105.0
df_sell.loc[idx_closed, 'ema_50_slope'] = -0.05
df_sell.loc[idx_closed, 'Close'] = 97.0
df_sell.loc[idx_closed, 'rsi'] = 50.0

df_sell.loc[idx_prev, 'macd_line'] = 0.05
df_sell.loc[idx_prev, 'macd_signal'] = 0.00
df_sell.loc[idx_prev, 'macd_hist'] = 0.05

df_sell.loc[idx_closed, 'macd_line'] = -0.05
df_sell.loc[idx_closed, 'macd_signal'] = 0.00
df_sell.loc[idx_closed, 'macd_hist'] = -0.05

df_4h_oversold = df_1h.copy()
df_4h_oversold['rsi'] = 25.0

res3 = analyze_low_risk_signal(df_sell, 'AUD/JPY', df_4h=df_4h_oversold)
print("\n--- 3. SELL WITH 4H RSI = 25.0 ---")
print(f"Action: {res3['action']} ({res3['action_jp']})")
print(f"Confidence: {res3['confidence']}%")
for r in res3['reasons']:
    print(f"  - {r}")
