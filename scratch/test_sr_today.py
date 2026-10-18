import os, sys
sys.path.append(os.getcwd())
import pandas as pd
import yfinance as yf
from datetime import datetime

# Test S/R guard and High-impact news guard logic on AUD/JPY at 2026-10-02 18:00/19:00
from trading_engine import fetch_pair_data, compute_indicators

df = fetch_pair_data('AUD/JPY', timeframe='1h', limit=100)
df = compute_indicators(df)

# Focus on bar at 2026-10-02 09:00 UTC (18:00 JST, notification time bar)
# Let's find index where closed bar was 18:00 JST (live row was 19:00 JST)
df_jst = df.copy()
df_jst.index = df_jst.index.tz_convert('Asia/Tokyo')

target_bar = df_jst.loc['2026-10-02 19:00:00+09:00']
idx_target = df_jst.index.get_loc(target_bar.name)
sub_df = df.iloc[:idx_target+1] # up to 19:00 live bar, closed bar is 18:00

closed_row = sub_df.iloc[-2]
live_row = sub_df.iloc[-1]
price = float(live_row['Close'])
atr = float(closed_row['atr'])
print(f"Price: {price}, ATR: {atr:.4f}")

# Lookback 36 bars (approx 1.5 days) for S/R
sr_lookback = min(36, len(sub_df) - 5)
recent_lows = sub_df['Low'].iloc[-sr_lookback-2:-2]
recent_highs = sub_df['High'].iloc[-sr_lookback-2:-2]
support = recent_lows.min()
resistance = recent_highs.max()

print(f"Recent Support (lowest in past 36h): {support:.3f}")
print(f"Recent Resistance (highest in past 36h): {resistance:.3f}")

# Check distance from price to support
dist_to_support = price - support
dist_pips = dist_to_support / 0.01
print(f"Distance to support: {dist_to_support:.3f} ({dist_pips:.1f} pips)")

# Buffer: 0.7 * ATR or 15 pips
buffer = max(atr * 0.7, 0.15)
print(f"Buffer threshold: {buffer:.3f}")

# Is near support?
is_near_support = (price <= support + buffer) and (price >= support - (atr * 0.2))
print(f"Is near support (Block SELL): {is_near_support}")
