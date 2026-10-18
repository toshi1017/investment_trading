import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, fetch_pair_data, compute_indicators, SUPPORTED_PAIRS
import pandas as pd

df = fetch_pair_data('EUR/USD', '1h', 4400)
df = compute_indicators(df)
pair_info = SUPPORTED_PAIRS['EUR/USD']
pip_val = pair_info['pip_value']
pip_conv = 150.0

balance = 100000.0
active_position = None
trades = []

for i in range(60, len(df)):
    current_bar = df.iloc[i]
    prev_bar = df.iloc[i-1]
    price = float(current_bar['Close'])
    high = float(current_bar['High'])
    low = float(current_bar['Low'])
    bar_time = current_bar.name.strftime('%Y-%m-%d %H:%M')

    if active_position is not None:
        pos_type = active_position['type']
        sl = active_position['sl']
        tp = active_position['tp']
        units = active_position['units']
        entry_p = active_position['entry_price']
        closed = False

        if pos_type == 'BUY':
            if low <= sl:
                closed = True
                exit_price = sl
            elif high >= tp:
                closed = True
                exit_price = tp
        elif pos_type == 'SELL':
            if high >= sl:
                closed = True
                exit_price = sl
            elif low <= tp:
                closed = True
                exit_price = tp

        if closed:
            diff = (exit_price - entry_p) if pos_type == 'BUY' else (entry_p - exit_price)
            pnl_jpy = diff * units * pip_conv
            balance += pnl_jpy
            trades.append((active_position['entry_time'], bar_time, pos_type, pnl_jpy, balance))
            active_position = None

    if active_position is None:
        c_price = float(current_bar['Close'])
        ema_20 = float(current_bar['ema_20'])
        ema_50 = float(current_bar['ema_50'])
        ema_200 = float(current_bar['ema_200'])
        ema_slope = float(current_bar['ema_50_slope']) if not pd.isna(current_bar['ema_50_slope']) else 0.0
        macd = float(current_bar['macd_line'])
        macd_sig = float(current_bar['macd_signal'])
        macd_hist = float(current_bar['macd_hist'])
        prev_macd = float(prev_bar['macd_line'])
        prev_sig = float(prev_bar['macd_signal'])
        prev_hist = float(prev_bar['macd_hist'])
        rsi = float(current_bar['rsi'])
        atr = float(current_bar['atr']) if not pd.isna(current_bar['atr']) else (price * 0.005)
        adx = float(current_bar['adx']) if not pd.isna(current_bar['adx']) else 25.0

        target_adx = 20.0
        sl_mult = 1.5
        min_pips = 15

        has_trend_strength = (adx >= target_adx)
        macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
        macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)
        macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
        macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

        is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
        is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

        if has_trend_strength and is_bull_trend and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
            sl_dist = max(atr * sl_mult, min_pips * pip_val)
            tp_dist = sl_dist * 1.8
            sl = price - sl_dist
            tp = price + tp_dist
            max_loss = balance * 0.015
            loss_per_u = sl_dist * pip_conv
            units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
            active_position = {'entry_time': bar_time, 'entry_price': price, 'type': 'BUY', 'sl': sl, 'tp': tp, 'units': units}
            if len(trades) < 5:
                print(f"Opened BUY at {bar_time}, price={price}, sl={sl}, tp={tp}, balance={balance}")

        elif has_trend_strength and is_bear_trend and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
            sl_dist = max(atr * sl_mult, min_pips * pip_val)
            tp_dist = sl_dist * 1.8
            sl = price + sl_dist
            tp = price - tp_dist
            max_loss = balance * 0.015
            loss_per_u = sl_dist * pip_conv
            units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
            active_position = {'entry_time': bar_time, 'entry_price': price, 'type': 'SELL', 'sl': sl, 'tp': tp, 'units': units}
            if len(trades) < 5:
                print(f"Opened SELL at {bar_time}, price={price}, sl={sl}, tp={tp}, balance={balance}")

print(f"\nTotal closed trades: {len(trades)}")
print(f"First 5 trades: {trades[:5]}")
print(f"Last 5 trades: {trades[-5:]}")
