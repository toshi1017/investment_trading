import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import fetch_pair_data, compute_indicators
import pandas as pd

df = fetch_pair_data('EUR/USD', '1h', 4400)
df = compute_indicators(df)

print("Null counts in df:")
print(df.isnull().sum())

print("\nSample rows in January 2026:")
print(df[['Close', 'ema_200', 'macd_line', 'macd_signal', 'rsi', 'adx']].head(10))

print("\nSample rows in April 2026:")
mid = df.iloc[len(df)//2]
print(df[['Close', 'ema_200', 'macd_line', 'macd_signal', 'rsi', 'adx']].iloc[2000:2005])

# Check signal conditions across the whole df
adx_count = 0
bull_count = 0
bear_count = 0
macd_buy_count = 0
rsi_buy_count = 0
full_buy_count = 0

for i in range(60, len(df)):
    row = df.iloc[i]
    prev = df.iloc[i-1]
    price = float(row['Close'])
    ema_200 = float(row['ema_200'])
    ema_50 = float(row['ema_50'])
    ema_slope = float(row['ema_50_slope'])
    macd = float(row['macd_line'])
    macd_sig = float(row['macd_signal'])
    macd_hist = float(row['macd_hist'])
    prev_macd = float(prev['macd_line'])
    prev_sig = float(prev['macd_signal'])
    prev_hist = float(prev['macd_hist'])
    rsi = float(row['rsi'])
    adx = float(row['adx'])

    has_adx = (adx >= 20.0)
    is_bull = (price > ema_200 or price > ema_50) and (ema_slope >= -0.01)
    macd_buy = ((prev_macd <= prev_sig and macd > macd_sig) or (macd > macd_sig and macd_hist > prev_hist and macd_hist > 0))
    rsi_buy = (40 <= rsi <= 62)

    if has_adx: adx_count += 1
    if is_bull: bull_count += 1
    if macd_buy: macd_buy_count += 1
    if rsi_buy: rsi_buy_count += 1
    if has_adx and is_bull and macd_buy and rsi_buy:
        full_buy_count += 1

print(f"\nStats out of {len(df)-60} bars:")
print(f"has_adx: {adx_count}")
print(f"is_bull: {bull_count}")
print(f"macd_buy: {macd_buy_count}")
print(f"rsi_buy: {rsi_buy_count}")
print(f"full_buy_count: {full_buy_count}")
