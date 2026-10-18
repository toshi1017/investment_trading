import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']

dfs = {}
for p in pairs:
    df = fetch_pair_data(p, timeframe='1h', limit=4400)
    df = compute_indicators(df)
    dfs[p] = df

def simulate(pair, tp_mult=1.8, be_trigger=None, strict_trend=False, cross_only=False, trailing_atr=None):
    df = dfs[pair]
    pair_info = SUPPORTED_PAIRS[pair]
    pip_val = pair_info['pip_value']
    sl_mult = pair_info.get('sl_multiplier', 1.8)
    min_pips = pair_info.get('min_pips', 15)
    target_adx = pair_info.get('adx_threshold', 22.0)
    quote_curr = pair_info.get('quote_currency', 'USD')
    pip_conv = 1.0 if quote_curr == 'JPY' else (110.0 if quote_curr == 'CAD' else 150.0)
    
    balance = 100000.0
    active_position = None
    trades = []
    
    for i in range(50, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i-1]
        high = float(current_bar['High'])
        low = float(current_bar['Low'])
        price = float(current_bar['Close'])
        
        if active_position is not None:
            pos_type = active_position['type']
            sl = active_position['sl']
            tp = active_position['tp']
            units = active_position['units']
            entry_p = active_position['entry_price']
            sl_dist = active_position['sl_dist']
            
            # Check Break-Even trigger
            if be_trigger is not None and not active_position.get('be_applied', False):
                if pos_type == 'BUY' and (high - entry_p) >= (sl_dist * be_trigger):
                    active_position['sl'] = entry_p + (min_pips * pip_val * 0.1) # breakeven + slight buffer
                    active_position['be_applied'] = True
                    sl = active_position['sl']
                elif pos_type == 'SELL' and (entry_p - low) >= (sl_dist * be_trigger):
                    active_position['sl'] = entry_p - (min_pips * pip_val * 0.1)
                    active_position['be_applied'] = True
                    sl = active_position['sl']
            
            closed = False
            exit_p = None
            if pos_type == 'BUY':
                if low <= sl:
                    closed = True
                    exit_p = sl
                elif high >= tp:
                    closed = True
                    exit_p = tp
            else:
                if high >= sl:
                    closed = True
                    exit_p = sl
                elif low <= tp:
                    closed = True
                    exit_p = tp
                    
            if closed:
                diff = (exit_p - entry_p) if pos_type == 'BUY' else (entry_p - exit_p)
                pnl = diff * units * pip_conv
                balance += pnl
                trades.append({'pnl': pnl, 'win': pnl > 0})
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
            
            has_trend_strength = (adx >= target_adx)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)
            
            if cross_only:
                buy_macd = macd_cross_up
                sell_macd = macd_cross_down
            else:
                buy_macd = macd_cross_up or macd_bullish_mom
                sell_macd = macd_cross_down or macd_bearish_mom
                
            if strict_trend:
                is_bull = (c_price > ema_200 and c_price > ema_50) and (ema_slope >= 0)
                is_bear = (c_price < ema_200 and c_price < ema_50) and (ema_slope <= 0)
            else:
                is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
                is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)
                
            sl_dist = max(atr * sl_mult, min_pips * pip_val)
            tp_dist = sl_dist * tp_mult
            max_loss = balance * 0.015
            loss_per_u = sl_dist * pip_conv
            units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
            
            if has_trend_strength and is_bull and buy_macd and (40 <= rsi <= 62):
                active_position = {
                    'type': 'BUY',
                    'entry_price': price,
                    'sl': price - sl_dist,
                    'tp': price + tp_dist,
                    'sl_dist': sl_dist,
                    'units': units,
                    'be_applied': False
                }
            elif has_trend_strength and is_bear and sell_macd and (38 <= rsi <= 60):
                active_position = {
                    'type': 'SELL',
                    'entry_price': price,
                    'sl': price + sl_dist,
                    'tp': price - tp_dist,
                    'sl_dist': sl_dist,
                    'units': units,
                    'be_applied': False
                }
                
    total_t = len(trades)
    wins = sum(1 for t in trades if t['win'])
    wr = (wins / total_t * 100) if total_t > 0 else 0
    pnl = sum(t['pnl'] for t in trades)
    pos_pnl = sum(t['pnl'] for t in trades if t['pnl'] > 0)
    neg_pnl = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
    pf = (pos_pnl / neg_pnl) if neg_pnl > 0 else 999.0
    return total_t, wins, wr, pnl, pf

print("Testing different configurations on 12-month data (4,400 bars):")
print("-" * 75)

configs = [
    ("1. Current Baseline (TP=1.8R, No BE)", dict(tp_mult=1.8, be_trigger=None, strict_trend=False, cross_only=False)),
    ("2. TP=1.5R (No BE)", dict(tp_mult=1.5, be_trigger=None, strict_trend=False, cross_only=False)),
    ("3. TP=1.4R (No BE)", dict(tp_mult=1.4, be_trigger=None, strict_trend=False, cross_only=False)),
    ("4. TP=1.3R (No BE)", dict(tp_mult=1.3, be_trigger=None, strict_trend=False, cross_only=False)),
    ("5. TP=1.5R + BE at 1.0R", dict(tp_mult=1.5, be_trigger=1.0, strict_trend=False, cross_only=False)),
    ("6. TP=1.8R + BE at 1.0R", dict(tp_mult=1.8, be_trigger=1.0, strict_trend=False, cross_only=False)),
    ("7. Strict MACD Cross Only (TP=1.8R)", dict(tp_mult=1.8, be_trigger=None, strict_trend=False, cross_only=True)),
    ("8. Strict MACD Cross Only (TP=1.5R)", dict(tp_mult=1.5, be_trigger=None, strict_trend=False, cross_only=True)),
    ("9. Strict Trend + TP=1.5R", dict(tp_mult=1.5, be_trigger=None, strict_trend=True, cross_only=False)),
    ("10. Strict Trend + Strict Cross + TP=1.5R", dict(tp_mult=1.5, be_trigger=None, strict_trend=True, cross_only=True)),
]

for label, cfg in configs:
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    for p in pairs:
        t, w, wr, pnl, pf = simulate(p, **cfg)
        tot_t += t
        tot_w += w
        tot_pnl += pnl
        # calculate pos/neg
    overall_wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
    print(f"{label:<42} | Trades: {tot_t:3d} | WinRate: {overall_wr:4.1f}% | NetPnL: {tot_pnl:+9.1f} JPY")
