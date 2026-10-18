import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']
dfs = {p: compute_indicators(fetch_pair_data(p, timeframe='1h', limit=8800)) for p in pairs}

def test_config(name, adx_dict, sl_dict, tp_dict, strict_trend=False, rsi_tight=False, macd_zero_filter=False):
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    pair_stats = {}
    
    for pair in pairs:
        df = dfs[pair]
        pair_info = SUPPORTED_PAIRS[pair]
        pip_val = pair_info['pip_value']
        quote_curr = pair_info['quote_currency']
        pip_conv = 1.0 if quote_curr == 'JPY' else 150.0
        
        target_adx = adx_dict.get(pair, 22.0)
        sl_m = sl_dict.get(pair, 1.8)
        tp_m = tp_dict.get(pair, 1.5)
        min_pips = pair_info.get('min_pips', 15)
        
        balance = 100000.0
        active_pos = None
        trades = []
        
        for i in range(50, len(df)):
            bar, prev = df.iloc[i], df.iloc[i-1]
            h, l, p = float(bar['High']), float(bar['Low']), float(bar['Close'])
            
            if active_pos is not None:
                closed, exit_p = False, None
                if active_pos['type'] == 'BUY':
                    if l <= active_pos['sl']: closed, exit_p = True, active_pos['sl']
                    elif h >= active_pos['tp']: closed, exit_p = True, active_pos['tp']
                else:
                    if h >= active_pos['sl']: closed, exit_p = True, active_pos['sl']
                    elif l <= active_pos['tp']: closed, exit_p = True, active_pos['tp']
                if closed:
                    diff = (exit_p - active_pos['p']) if active_pos['type'] == 'BUY' else (active_pos['p'] - exit_p)
                    pnl = diff * active_pos['u'] * pip_conv
                    balance += pnl
                    trades.append(pnl)
                    active_pos = None
                    
            if active_pos is None:
                adx = float(bar['adx'])
                if adx >= target_adx:
                    m, s = float(bar['macd_line']), float(bar['macd_signal'])
                    pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
                    cup = (pm <= ps) and (m > s)
                    cdown = (pm >= ps) and (m < s)
                    
                    e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
                    slope = float(bar['ema_50_slope'])
                    rsi = float(bar['rsi'])
                    
                    if strict_trend:
                        is_bull = (p > e200 and p > e50 and e50 >= e200) and (slope >= 0)
                        is_bear = (p < e200 and p < e50 and e50 <= e200) and (slope <= 0)
                    else:
                        is_bull = (p > e200 or p > e50) and (slope >= -0.01)
                        is_bear = (p < e200 or p < e50) and (slope <= 0.01)
                        
                    if rsi_tight:
                        rsi_buy = (42 <= rsi <= 58)
                        rsi_sell = (42 <= rsi <= 58)
                    else:
                        rsi_buy = (40 <= rsi <= 62)
                        rsi_sell = (38 <= rsi <= 60)
                        
                    sl_dist = max(float(bar['atr']) * sl_m, min_pips * pip_val)
                    tp_dist = sl_dist * tp_m
                    u = max(1000, int((balance * 0.015 / (sl_dist * pip_conv)) // 1000) * 1000)
                    
                    if cup and is_bull and rsi_buy:
                        active_pos = {'type': 'BUY', 'p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'u': u}
                    elif cdown and is_bear and rsi_sell:
                        active_pos = {'type': 'SELL', 'p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'u': u}
                        
        t = len(trades)
        w = sum(1 for x in trades if x > 0)
        pnl = sum(trades)
        wr = (w / t * 100) if t > 0 else 0
        pair_stats[pair] = (t, w, wr, pnl)
        tot_t += t
        tot_w += w
        tot_pnl += pnl
        tot_pos += sum(x for x in trades if x > 0)
        tot_neg += abs(sum(x for x in trades if x < 0))
        
    overall_wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
    pf = (tot_pos / tot_neg) if tot_neg > 0 else 999.0
    print(f"\n[{name}]")
    print(f"  全体: {tot_t:3d}戦 {tot_w:2d}勝 {tot_t-tot_w:2d}敗 (勝率: {overall_wr:4.1f}%) | 純損益: {tot_pnl:+8.1f}円 | PF: {pf:4.2f}")
    for p, (t, w, wr, pnl) in pair_stats.items():
        print(f"    {p:8s}: {t:2d}戦 {w:2d}勝 ({wr:4.1f}%) | {pnl:+7.1f}円")

# Baseline
test_config("1. Baseline", {}, {}, {})

# Test Higher ADX
test_config("2. ADX=24 for EUR/USD & GBP/USD", {'EUR/USD': 24.0, 'GBP/USD': 24.0}, {}, {})
test_config("3. ADX=25 for all", {p: 25.0 for p in pairs}, {}, {})

# Test Wider SL multiplier (noise tolerance)
test_config("4. SL=2.0x for all", {}, {p: 2.0 for p in pairs}, {})
test_config("5. SL=2.0x + ADX=24 for USD pairs", {'EUR/USD': 24.0, 'GBP/USD': 24.0}, {p: 2.0 for p in pairs}, {})

# Test TP=1.4R vs 1.5R vs 1.6R
test_config("6. TP=1.4R", {}, {}, {p: 1.4 for p in pairs})
test_config("7. TP=1.4R + SL=2.0x", {}, {p: 2.0 for p in pairs}, {p: 1.4 for p in pairs})

# Test Strict Trend
test_config("8. Strict Trend (EMA50 & EMA200 aligned)", {}, {}, {}, strict_trend=True)
test_config("9. Strict Trend + TP=1.4R", {}, {}, {p: 1.4 for p in pairs}, strict_trend=True)

# Test RSI Tight
test_config("10. RSI Sweet Spot (42-58)", {}, {}, {}, rsi_tight=True)
test_config("11. Strict Trend + RSI Tight + TP=1.4R", {}, {}, {p: 1.4 for p in pairs}, strict_trend=True, rsi_tight=True)
