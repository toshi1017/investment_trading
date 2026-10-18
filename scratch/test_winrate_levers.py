import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']
prepared = {}

for p in pairs:
    df = compute_indicators(fetch_pair_data(p, timeframe='1h', limit=8800))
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
        'plus_di': df['plus_di'].values if 'plus_di' in df else np.zeros(len(df)),
        'minus_di': df['minus_di'].values if 'minus_di' in df else np.zeros(len(df)),
        'macd': df['macd_line'].values,
        'sig': df['macd_signal'].values,
        'hist': df['macd_hist'].values,
        'ema20': df['ema_20'].values,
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

def simulate(name, tp_mult=1.5, sl_mult=1.8, adx_dict=None, dmi_filter=False, hist_expand=False, ema_align=False, tp_dict=None):
    if adx_dict is None: adx_dict = {}
    if tp_dict is None: tp_dict = {}
    
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    pair_res = {}
    
    for p in pairs:
        d = prepared[p]
        target_adx = adx_dict.get(p, 22.0)
        curr_tp = tp_dict.get(p, tp_mult)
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
                    m, s, hst = d['macd'][i], d['sig'][i], d['hist'][i]
                    pm, ps, phst = d['macd'][i-1], d['sig'][i-1], d['hist'][i-1]
                    cup = (pm <= ps) and (m > s)
                    cdown = (pm >= ps) and (m < s)
                    
                    e20, e50, e200 = d['ema20'][i], d['ema50'][i], d['ema200'][i]
                    slope = d['slope'][i]
                    rsi_val = d['rsi'][i]
                    p_di, m_di = d['plus_di'][i], d['minus_di'][i]
                    
                    is_bull = (c > e200 or c > e50) and (slope >= -0.01)
                    is_bear = (c < e200 or c < e50) and (slope <= 0.01)
                    
                    if ema_align:
                        is_bull = is_bull and (e20 >= e50)
                        is_bear = is_bear and (e20 <= e50)
                        
                    if dmi_filter:
                        is_bull = is_bull and (p_di > m_di)
                        is_bear = is_bear and (m_di > p_di)
                        
                    if hist_expand:
                        is_bull = is_bull and (hst > phst)
                        is_bear = is_bear and (hst < phst)
                    
                    rsi_buy = (40 <= rsi_val <= 62)
                    rsi_sell = (38 <= rsi_val <= 60)
                        
                    sl_dist = max(d['atr'][i] * sl_mult, min_pips * pip_val)
                    tp_dist = sl_dist * curr_tp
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
    print(f"  全体: {tot_t:3d}戦 {tot_w:2d}勝 {tot_t-tot_w:2d}敗 | 勝率: {overall_wr:4.1f}% | 損益: {tot_pnl:+8.1f}円 | PF: {pf:4.2f}")
    for p, (t, w, wr, pnl) in pair_res.items():
        print(f"    {p:8s}: {t:2d}戦 {w:2d}勝 ({wr:4.1f}%) | {pnl:+7.1f}円")

simulate("A0. ベースライン (TP 1.5R)", tp_mult=1.5)
simulate("A1. TP 1.2R", tp_mult=1.2)
simulate("A2. TP 1.25R", tp_mult=1.25)
simulate("A3. TP 1.3R", tp_mult=1.3)
simulate("A4. TP 1.35R", tp_mult=1.35)
simulate("A5. DMI方向フィルター (+DI > -DI for Buy)", dmi_filter=True, tp_mult=1.5)
simulate("A6. DMI + TP 1.3R", dmi_filter=True, tp_mult=1.3)
simulate("A7. DMI + TP 1.4R", dmi_filter=True, tp_mult=1.4)
simulate("A8. EMA20/50 整列フィルター (EMA20 > EMA50 for Buy)", ema_align=True, tp_mult=1.5)
simulate("A9. EMA20/50 + TP 1.3R", ema_align=True, tp_mult=1.3)
simulate("A10. EMA20/50 + TP 1.4R", ema_align=True, tp_mult=1.4)
simulate("A11. DMI + EMA整列 + TP 1.4R", dmi_filter=True, ema_align=True, tp_mult=1.4)
simulate("A12. DMI + EMA整列 + TP 1.3R", dmi_filter=True, ema_align=True, tp_mult=1.3)
simulate("A13. ヒストグラム拡大 + TP 1.4R", hist_expand=True, tp_mult=1.4)
simulate("A14. 銘柄別TP (USD系1.3R, JPY系1.5R)", tp_dict={'EUR/USD': 1.3, 'GBP/USD': 1.3, 'CAD/JPY': 1.5, 'AUD/JPY': 1.5})
simulate("A15. 銘柄別TP (USD系1.25R, JPY系1.5R)", tp_dict={'EUR/USD': 1.25, 'GBP/USD': 1.25, 'CAD/JPY': 1.5, 'AUD/JPY': 1.5})
simulate("A16. DMI + 銘柄別TP (USD系1.3R, JPY系1.5R)", dmi_filter=True, tp_dict={'EUR/USD': 1.3, 'GBP/USD': 1.3, 'CAD/JPY': 1.5, 'AUD/JPY': 1.5})
