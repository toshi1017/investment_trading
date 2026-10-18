import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']
print("Fetching data for 4 pairs...", flush=True)

dfs = {}
for p in pairs:
    print(f"  Fetching {p}...", flush=True)
    df = fetch_pair_data(p, timeframe='1h', limit=8800)
    dfs[p] = compute_indicators(df)
    print(f"  {p}: {len(dfs[p])} bars ready", flush=True)

# Pre-extract numpy arrays for blazing speed
prepared = {}
for p in pairs:
    df = dfs[p]
    info = SUPPORTED_PAIRS[p]
    quote_curr = info['quote_currency']
    pip_val = info['pip_value']
    pip_conv = 1.0 if quote_curr == 'JPY' else 150.0
    min_pips = info.get('min_pips', 15)
    
    prepared[p] = {
        'high': df['High'].values,
        'low': df['Low'].values,
        'close': df['Close'].values,
        'adx': df['adx'].values,
        'macd': df['macd_line'].values,
        'sig': df['macd_signal'].values,
        'ema50': df['ema_50'].values,
        'ema200': df['ema_200'].values,
        'slope': df['ema_50_slope'].fillna(0.0).values,
        'rsi': df['rsi'].values,
        'atr': df['atr'].fillna(df['Close'] * 0.005).values,
        'pip_val': pip_val,
        'pip_conv': pip_conv,
        'min_pips': min_pips,
        'n': len(df)
    }

def run_simulation(name, adx_dict=None, sl_dict=None, tp_mult=1.5, strict_ema=False, rsi_tight=False):
    if adx_dict is None: adx_dict = {}
    if sl_dict is None: sl_dict = {}
    
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    pair_res = {}
    
    for p in pairs:
        d = prepared[p]
        target_adx = adx_dict.get(p, 22.0)
        sl_m = sl_dict.get(p, 1.8)
        min_pips = d['min_pips']
        pip_val = d['pip_val']
        pip_conv = d['pip_conv']
        n = d['n']
        
        balance = 100000.0
        active = None
        trades = []
        
        for i in range(60, n):
            h, l, c = d['high'][i], d['low'][i], d['close'][i]
            
            # Check exit
            if active is not None:
                closed, exit_p = False, 0.0
                if active['type'] == 'BUY':
                    if l <= active['sl']: closed, exit_p = True, active['sl']
                    elif h >= active['tp']: closed, exit_p = True, active['tp']
                else:
                    if h >= active['sl']: closed, exit_p = True, active['sl']
                    elif l <= active['tp']: closed, exit_p = True, active['tp']
                if closed:
                    diff = (exit_p - active['entry']) if active['type'] == 'BUY' else (active['entry'] - exit_p)
                    pnl = diff * active['units'] * pip_conv
                    balance += pnl
                    trades.append(pnl)
                    active = None
            
            # Check entry
            if active is None:
                adx_val = d['adx'][i]
                if adx_val >= target_adx:
                    m, s = d['macd'][i], d['sig'][i]
                    pm, ps = d['macd'][i-1], d['sig'][i-1]
                    cup = (pm <= ps) and (m > s)
                    cdown = (pm >= ps) and (m < s)
                    
                    e50, e200 = d['ema50'][i], d['ema200'][i]
                    slope = d['slope'][i]
                    rsi_val = d['rsi'][i]
                    
                    if strict_ema:
                        is_bull = (c > e200 and c > e50 and e50 >= e200) and (slope >= 0.0)
                        is_bear = (c < e200 and c < e50 and e50 <= e200) and (slope <= 0.0)
                    else:
                        is_bull = (c > e200 or c > e50) and (slope >= -0.01)
                        is_bear = (c < e200 or c < e50) and (slope <= 0.01)
                    
                    if rsi_tight:
                        rsi_buy = (42 <= rsi_val <= 58)
                        rsi_sell = (42 <= rsi_val <= 58)
                    else:
                        rsi_buy = (40 <= rsi_val <= 62)
                        rsi_sell = (38 <= rsi_val <= 60)
                        
                    sl_dist = max(d['atr'][i] * sl_m, min_pips * pip_val)
                    tp_dist = sl_dist * tp_mult
                    loss_per_u = sl_dist * pip_conv
                    units = max(1000, int((balance * 0.015 / loss_per_u) // 1000) * 1000)
                    
                    if cup and is_bull and rsi_buy:
                        active = {'type': 'BUY', 'entry': c, 'sl': c - sl_dist, 'tp': c + tp_dist, 'units': units}
                    elif cdown and is_bear and rsi_sell:
                        active = {'type': 'SELL', 'entry': c, 'sl': c + sl_dist, 'tp': c - tp_dist, 'units': units}
                        
        t = len(trades)
        w = sum(1 for x in trades if x > 0)
        pnl = sum(trades)
        wr = (w / t * 100) if t > 0 else 0
        pair_res[p] = (t, w, wr, pnl)
        tot_t += t
        tot_w += w
        tot_pnl += pnl
        tot_pos += sum(x for x in trades if x > 0)
        tot_neg += abs(sum(x for x in trades if x < 0))
        
    overall_wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
    pf = (tot_pos / tot_neg) if tot_neg > 0 else 999.0
    print(f"\n[{name}]")
    print(f"  合計: {tot_t:3d}戦 {tot_w:2d}勝 {tot_t-tot_w:2d}敗 | 勝率: {overall_wr:4.1f}% | 損益: {tot_pnl:+8.1f}円 | PF: {pf:4.2f}", flush=True)
    for p, (t, w, wr, pnl) in pair_res.items():
        print(f"    {p:8s}: {t:2d}戦 {w:2d}勝 ({wr:4.1f}%) | {pnl:+7.1f}円", flush=True)

print("Starting simulations...", flush=True)
run_simulation("1. 現行ベースライン (TP 1.5R, SL 1.8x, ADX 22)")
run_simulation("2. TP 1.3R (利確を早めて勝率重視)", tp_mult=1.3)
run_simulation("3. TP 1.4R (バランス型微調整)", tp_mult=1.4)
run_simulation("4. SL 2.0x (ノイズ・ヒゲ耐性強化)", sl_dict={p: 2.0 for p in pairs})
run_simulation("5. SL 2.2x (ゆったりストップ)", sl_dict={p: 2.2 for p in pairs})
run_simulation("6. TP 1.3R + SL 2.0x", sl_dict={p: 2.0 for p in pairs}, tp_mult=1.3)
run_simulation("7. TP 1.4R + SL 2.0x", sl_dict={p: 2.0 for p in pairs}, tp_mult=1.4)
run_simulation("8. USD系ADX厳選 (EUR,GBP=24) + TP 1.4R", adx_dict={'EUR/USD': 24.0, 'GBP/USD': 24.0}, tp_mult=1.4)
run_simulation("9. USD系ADX厳選 (EUR,GBP=24) + SL 2.0x", adx_dict={'EUR/USD': 24.0, 'GBP/USD': 24.0}, sl_dict={p: 2.0 for p in pairs})
run_simulation("10. USD系ADX=24 + SL 2.0x + TP 1.4R", adx_dict={'EUR/USD': 24.0, 'GBP/USD': 24.0}, sl_dict={p: 2.0 for p in pairs}, tp_mult=1.4)
run_simulation("11. Strict EMA (完全順張りトレンド一致)", strict_ema=True)
run_simulation("12. Strict EMA + TP 1.4R", strict_ema=True, tp_mult=1.4)
run_simulation("13. Strict EMA + SL 2.0x", strict_ema=True, sl_dict={p: 2.0 for p in pairs})
run_simulation("14. Strict EMA + SL 2.0x + TP 1.4R", strict_ema=True, sl_dict={p: 2.0 for p in pairs}, tp_mult=1.4)
run_simulation("15. RSI Sweet Spot (42-58)", rsi_tight=True)
