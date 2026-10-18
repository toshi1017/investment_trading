import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

def run_custom_backtest(sym, lookback, strict_ema200=False, adx_override=None, sl_mult_override=None):
    pair_info = SUPPORTED_PAIRS[sym]
    df = fetch_pair_data(sym, timeframe='1h', limit=lookback)
    df = compute_indicators(df)
    
    pip_val = pair_info['pip_value']
    quote_curr = pair_info.get('quote_currency', 'USD')
    pip_conv = 1.0 if quote_curr == 'JPY' else 150.0
    decimals = pair_info.get('decimals', 5)
    
    target_adx = adx_override if adx_override is not None else pair_info.get('adx_threshold', 20.0)
    sl_mult = sl_mult_override if sl_mult_override is not None else pair_info.get('sl_multiplier', 1.5)
    min_pips = pair_info.get('min_pips', 15)

    balance = 100000.0
    initial_balance = balance
    risk_pct = 1.5
    trades = []
    active_position = None

    for i in range(60, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i - 1]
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
                trades.append({
                    'pnl_jpy': round(pnl_jpy, 1),
                    'win': pnl_jpy > 0
                })
                active_position = None

        if active_position is None:
            c_price = float(current_bar['Close'])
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

            has_trend = (adx >= target_adx)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

            if strict_ema200:
                # STRICT: Only buy when price > EMA 200 AND price > EMA 50
                is_bull = (c_price > ema_200 and c_price > ema_50 and ema_slope >= 0)
                is_bear = (c_price < ema_200 and c_price < ema_50 and ema_slope <= 0)
            else:
                is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
                is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            if has_trend and is_bull and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price - sl_dist
                tp = price + tp_dist
                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_position = {'type': 'BUY', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            elif has_trend and is_bear and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price + sl_dist
                tp = price - tp_dist
                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_position = {'type': 'SELL', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    tot_trades = len(trades)
    win_rate = round((len(wins) / tot_trades * 100), 1) if tot_trades > 0 else 0
    tot_profit = sum(t['pnl_jpy'] for t in wins)
    tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
    pf = round(tot_profit / tot_loss, 2) if tot_loss > 0 else 999.0
    net_pnl = balance - initial_balance

    return {
        'symbol': sym,
        'trades': tot_trades,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': win_rate,
        'net_pnl': round(net_pnl, 1),
        'tot_profit': round(tot_profit, 1),
        'tot_loss': round(tot_loss, 1),
        'pf': pf
    }

pairs = ['EUR/USD', 'USD/JPY', 'USD/CAD', 'NZD/USD', 'AUD/JPY']

print("=== Comparison: Current vs Strict EMA 200 Trend Alignment ===")
for lb in [700, 2200, 4400]:
    print(f"\n--- Lookback: {lb} bars ---")
    print(f"{'SYM':8} | {'CURRENT NET':12} {'WR':6} {'PF':5} | {'STRICT EMA200 NET':17} {'WR':6} {'PF':5}")
    print("-" * 65)
    tot_cur = 0
    tot_strict = 0
    for sym in pairs:
        r_cur = run_custom_backtest(sym, lb, strict_ema200=False)
        r_str = run_custom_backtest(sym, lb, strict_ema200=True)
        tot_cur += r_cur['net_pnl']
        tot_strict += r_str['net_pnl']
        print(f"{sym:8} | {r_cur['net_pnl']:+9.1f}円 {r_cur['win_rate']:4.1f}% {r_cur['pf']:4.2f} | {r_str['net_pnl']:+9.1f}円 {r_str['win_rate']:4.1f}% {r_str['pf']:4.2f}")
    print(f"TOTAL:   | Current: {tot_cur:+10.1f}円 | Strict EMA200: {tot_strict:+10.1f}円")
