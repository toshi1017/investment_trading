import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

# Let's inspect EUR/USD trades in 4400 bars
df = fetch_pair_data('EUR/USD', '1h', 4400)
df = compute_indicators(df)

# Let's see what happens to trades under different Take Profit ratios (1.2, 1.4, 1.5, 1.8, 2.0)
# and ADX thresholds (20, 22, 24, 26)
def evaluate_strategy(adx_th, rr_ratio, sl_m, rsi_min=40, rsi_max=62):
    balance = 100000.0
    pip_val = 0.0001
    pip_conv = 150.0
    trades = []
    active_pos = None

    for i in range(60, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i-1]
        price = float(current_bar['Close'])
        high = float(current_bar['High'])
        low = float(current_bar['Low'])

        if active_pos:
            closed = False
            if active_pos['type'] == 'BUY':
                if low <= active_pos['sl']:
                    closed = True
                    exit_p = active_pos['sl']
                elif high >= active_pos['tp']:
                    closed = True
                    exit_p = active_pos['tp']
            else:
                if high >= active_pos['sl']:
                    closed = True
                    exit_p = active_pos['sl']
                elif low <= active_pos['tp']:
                    closed = True
                    exit_p = active_pos['tp']

            if closed:
                diff = (exit_p - active_pos['p']) if active_pos['type'] == 'BUY' else (active_pos['p'] - exit_p)
                pnl = diff * active_pos['units'] * pip_conv
                balance += pnl
                trades.append(pnl)
                active_pos = None

        if not active_pos:
            c_price = float(current_bar['Close'])
            ema_50 = float(current_bar['ema_50'])
            ema_200 = float(current_bar['ema_200'])
            ema_slope = float(current_bar['ema_50_slope'])
            macd = float(current_bar['macd_line'])
            macd_sig = float(current_bar['macd_signal'])
            macd_hist = float(current_bar['macd_hist'])
            prev_macd = float(prev_bar['macd_line'])
            prev_sig = float(prev_bar['macd_signal'])
            prev_hist = float(prev_bar['macd_hist'])
            rsi = float(current_bar['rsi'])
            atr = float(current_bar['atr']) if not pd.isna(current_bar['atr']) else (price * 0.005)
            adx = float(current_bar['adx']) if not pd.isna(current_bar['adx']) else 25.0

            has_trend = (adx >= adx_th)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

            is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
            is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            if has_trend and is_bull and (macd_cross_up or macd_bullish_mom) and (rsi_min <= rsi <= rsi_max):
                sl_dist = max(atr * sl_m, 15 * pip_val)
                tp_dist = sl_dist * rr_ratio
                sl = price - sl_dist
                tp = price + tp_dist
                units = max(1000, int((balance * 0.015 / (sl_dist * pip_conv)) // 1000) * 1000)
                active_pos = {'type': 'BUY', 'p': price, 'sl': sl, 'tp': tp, 'units': units}
            elif has_trend and is_bear and (macd_cross_down or macd_bearish_mom) and ((rsi_min - 2) <= rsi <= (rsi_max - 2)):
                sl_dist = max(atr * sl_m, 15 * pip_val)
                tp_dist = sl_dist * rr_ratio
                sl = price + sl_dist
                tp = price - tp_dist
                units = max(1000, int((balance * 0.015 / (sl_dist * pip_conv)) // 1000) * 1000)
                active_pos = {'type': 'SELL', 'p': price, 'sl': sl, 'tp': tp, 'units': units}

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]
    tot = len(trades)
    wr = len(wins) / tot * 100 if tot > 0 else 0
    w_sum = sum(wins)
    l_sum = abs(sum(losses))
    pf = w_sum / l_sum if l_sum > 0 else 999
    return tot, len(wins), len(losses), round(wr, 1), round(balance - 100000.0, 1), round(pf, 2)

print("=== EUR/USD Parameter Tuning for 4400 bars (12m) ===")
for adx in [20, 22, 24, 25]:
    for rr in [1.2, 1.4, 1.5, 1.8, 2.0]:
        for sl_m in [1.5, 1.8, 2.0]:
            tot, w, l, wr, pnl, pf = evaluate_strategy(adx, rr, sl_m)
            if pnl > 5000:
                print(f"ADX {adx:2d} | RR 1:{rr:3.1f} | SL {sl_m:3.1f} => {tot:2d}t {w:2d}W {l:2d}L ({wr:4.1f}%) | Net: {pnl:+8.1f}円 | PF: {pf:4.2f}")
