import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']

dfs = {p: compute_indicators(fetch_pair_data(p, timeframe='1h', limit=4400)) for p in pairs}

# Let's test combinations of filters to see what yields 45%+ or 50%+ win rate:
# Filter A: Only Fresh MACD Cross (within 2 bars) vs Any momentum
# Filter B: RSI Sweet Spot (45-55) vs (40-62)
# Filter C: Higher ADX (>= 25 or 28)
# Filter D: Price above/below EMA50 AND EMA200 (both)
# Filter E: Higher timeframe (e.g. 24-period EMA or 100-period EMA alignment)
# Filter F: Dynamic TP (1.4R, 1.5R, 1.6R)

def evaluate(filter_name, test_fn):
    print(f"\n--- {filter_name} ---")
    for lb, name in [(700, "2ヶ月"), (2200, "6ヶ月"), (4400, "12ヶ月")]:
        tot_t, tot_w, tot_pnl = 0, 0, 0.0
        tot_pos, tot_neg = 0.0, 0.0
        
        for pair in pairs:
            df = dfs[pair].iloc[-lb:]
            pair_info = SUPPORTED_PAIRS[pair]
            pip_val = pair_info['pip_value']
            sl_mult = pair_info.get('sl_multiplier', 1.8)
            min_pips = pair_info.get('min_pips', 15)
            target_adx = pair_info.get('adx_threshold', 22.0)
            quote_curr = pair_info.get('quote_currency', 'USD')
            pip_conv = 1.0 if quote_curr == 'JPY' else (110.0 if quote_curr == 'CAD' else 150.0)
            
            balance = 100000.0
            active_pos = None
            trades = []
            
            for i in range(50, len(df)):
                bar = df.iloc[i]
                prev = df.iloc[i-1]
                prev2 = df.iloc[i-2]
                h, l, p = float(bar['High']), float(bar['Low']), float(bar['Close'])
                
                if active_pos is not None:
                    closed = False
                    exit_p = None
                    if active_pos['type'] == 'BUY':
                        if l <= active_pos['sl']:
                            closed = True
                            exit_p = active_pos['sl']
                        elif h >= active_pos['tp']:
                            closed = True
                            exit_p = active_pos['tp']
                    else:
                        if h >= active_pos['sl']:
                            closed = True
                            exit_p = active_pos['sl']
                        elif l <= active_pos['tp']:
                            closed = True
                            exit_p = active_pos['tp']
                            
                    if closed:
                        diff = (exit_p - active_pos['entry_p']) if active_pos['type'] == 'BUY' else (active_pos['entry_p'] - exit_p)
                        pnl = diff * active_pos['units'] * pip_conv
                        balance += pnl
                        trades.append(pnl)
                        active_pos = None
                        
                if active_pos is None:
                    sig, tp_m = test_fn(bar, prev, prev2, target_adx)
                    if sig in ['BUY', 'SELL']:
                        sl_dist = max(float(bar['atr']) * sl_mult, min_pips * pip_val)
                        tp_dist = sl_dist * tp_m
                        max_loss = balance * 0.015
                        units = max(1000, int((max_loss / (sl_dist * pip_conv)) // 1000) * 1000)
                        if sig == 'BUY':
                            active_pos = {'type': 'BUY', 'entry_p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'units': units}
                        else:
                            active_pos = {'type': 'SELL', 'entry_p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'units': units}
                            
            t_cnt = len(trades)
            w_cnt = sum(1 for x in trades if x > 0)
            tot_t += t_cnt
            tot_w += w_cnt
            tot_pnl += sum(trades)
            tot_pos += sum(x for x in trades if x > 0)
            tot_neg += abs(sum(x for x in trades if x < 0))
            
        wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
        pf = (tot_pos / tot_neg) if tot_neg > 0 else 999.0
        print(f"  {name:6s} | Trades: {tot_t:3d} (勝:{tot_w:3d} 負:{tot_t-tot_w:3d}) | 勝率: {wr:4.1f}% | 純損益: {tot_pnl:+9.1f} JPY | PF: {pf:4.2f}")

# Strategy 1: Fresh Cross Only + TP 1.5R
def test_fresh_cross_tp15(bar, prev, prev2, target_adx):
    adx = float(bar['adx'])
    if adx < target_adx:
        return None, 1.5
    c_p = float(bar['Close'])
    e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
    slope = float(bar['ema_50_slope'])
    rsi = float(bar['rsi'])
    m, s = float(bar['macd_line']), float(bar['macd_signal'])
    pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
    
    cross_up = (pm <= ps) and (m > s)
    cross_down = (pm >= ps) and (m < s)
    
    if cross_up and (c_p > e200 or c_p > e50) and slope >= -0.01 and (40 <= rsi <= 62):
        return 'BUY', 1.5
    if cross_down and (c_p < e200 or c_p < e50) and slope <= 0.01 and (38 <= rsi <= 60):
        return 'SELL', 1.5
    return None, 1.5

# Strategy 2: Strong Trend Alignment (both e50 & e200) + Fresh Cross + TP 1.5R
def test_strong_trend_fresh_tp15(bar, prev, prev2, target_adx):
    adx = float(bar['adx'])
    if adx < target_adx:
        return None, 1.5
    c_p = float(bar['Close'])
    e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
    slope = float(bar['ema_50_slope'])
    rsi = float(bar['rsi'])
    m, s = float(bar['macd_line']), float(bar['macd_signal'])
    pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
    
    cross_up = (pm <= ps) and (m > s)
    cross_down = (pm >= ps) and (m < s)
    
    if cross_up and (c_p > e50 and c_p > e200 and e50 > e200) and slope > 0 and (42 <= rsi <= 60):
        return 'BUY', 1.5
    if cross_down and (c_p < e50 and c_p < e200 and e50 < e200) and slope < 0 and (40 <= rsi <= 58):
        return 'SELL', 1.5
    return None, 1.5

# Strategy 3: Pullback Sweet Spot (RSI 44-56, price near EMA20/50, momentum turn) + TP 1.5R
def test_pullback_sweetspot(bar, prev, prev2, target_adx):
    adx = float(bar['adx'])
    if adx < target_adx:
        return None, 1.5
    c_p = float(bar['Close'])
    e20, e50, e200 = float(bar['ema_20']), float(bar['ema_50']), float(bar['ema_200'])
    slope = float(bar['ema_50_slope'])
    rsi = float(bar['rsi'])
    m, s, h = float(bar['macd_line']), float(bar['macd_signal']), float(bar['macd_hist'])
    pm, ps, ph = float(prev['macd_line']), float(prev['macd_signal']), float(prev['macd_hist'])
    
    # Uptrend: e50 > e200 or price > e200
    is_bull = (c_p > e200) and (e50 >= e200) and (slope >= 0)
    is_bear = (c_p < e200) and (e50 <= e200) and (slope <= 0)
    
    macd_turning_up = (pm <= ps and m > s) or (m > s and h > ph and h > 0)
    macd_turning_down = (pm >= ps and m < s) or (m < s and h < ph and h < 0)
    
    if is_bull and macd_turning_up and (44 <= rsi <= 58):
        return 'BUY', 1.5
    if is_bear and macd_turning_down and (42 <= rsi <= 56):
        return 'SELL', 1.5
    return None, 1.5

# Strategy 4: High Confidence (Strong Signal Only) - What confidence >= 80 produces
def test_high_confidence_only(bar, prev, prev2, target_adx):
    adx = float(bar['adx'])
    if adx < target_adx:
        return None, 1.6
    c_p = float(bar['Close'])
    e20, e50, e200 = float(bar['ema_20']), float(bar['ema_50']), float(bar['ema_200'])
    slope = float(bar['ema_50_slope'])
    rsi = float(bar['rsi'])
    m, s, h = float(bar['macd_line']), float(bar['macd_signal']), float(bar['macd_hist'])
    pm, ps, ph = float(prev['macd_line']), float(prev['macd_signal']), float(prev['macd_hist'])
    
    # Must have clear golden cross and strong trend
    is_strong_up = (c_p > e50) and (e50 > e200) and (c_p > e200) and (slope > 0)
    is_strong_down = (c_p < e50) and (e50 < e200) and (c_p < e200) and (slope < 0)
    
    cross_up = (pm <= ps) and (m > s)
    cross_down = (pm >= ps) and (m < s)
    
    if cross_up and is_strong_up and (42 <= rsi <= 58):
        return 'BUY', 1.6
    if cross_down and is_strong_down and (42 <= rsi <= 58):
        return 'SELL', 1.6
    return None, 1.6

evaluate("Strategy 1: Fresh Cross Only + TP 1.5R", test_fresh_cross_tp15)
evaluate("Strategy 2: Strong Trend Alignment + Fresh Cross + TP 1.5R", test_strong_trend_fresh_tp15)
evaluate("Strategy 3: Pullback Sweet Spot (RSI 44-58) + TP 1.5R", test_pullback_sweetspot)
evaluate("Strategy 4: High Confidence (Confidence >= 85) + TP 1.6R", test_high_confidence_only)
