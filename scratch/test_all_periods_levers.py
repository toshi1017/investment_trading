import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']

# Fetch maximum 8800 bars
raw_dfs = {}
for p in pairs:
    df = compute_indicators(fetch_pair_data(p, timeframe='1h', limit=8800))
    raw_dfs[p] = df

def eval_period(bars, label, ema_align=False, tp_mult=1.5, adx_dict=None):
    if adx_dict is None: adx_dict = {}
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    
    for p in pairs:
        full_df = raw_dfs[p]
        df = full_df.iloc[-bars:] if len(full_df) > bars else full_df
        n = len(df)
        
        info = SUPPORTED_PAIRS[p]
        quote_curr = info['quote_currency']
        pip_val = info['pip_value']
        pip_conv = 1.0 if quote_curr == 'JPY' else 150.0
        min_pips = info.get('min_pips', 15)
        target_adx = adx_dict.get(p, 22.0)
        
        high = df['High'].values
        low = df['Low'].values
        close = df['Close'].values
        adx = df['adx'].values
        macd = df['macd_line'].values
        sig = df['macd_signal'].values
        e20 = df['ema_20'].values
        e50 = df['ema_50'].values
        e200 = df['ema_200'].values
        slope = df['ema_50_slope'].fillna(0.0).values
        rsi = df['rsi'].values
        atr = df['atr'].fillna(df['Close'] * 0.005).values
        
        balance = 100000.0
        active = None
        trades = []
        
        for i in range(min(60, n - 10), n):
            h, l, c = high[i], low[i], close[i]
            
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
                    
            if active is None:
                adx_val = adx[i]
                if adx_val >= target_adx:
                    m, s = macd[i], sig[i]
                    pm, ps = macd[i-1], sig[i-1]
                    cup = (pm <= ps) and (m > s)
                    cdown = (pm >= ps) and (m < s)
                    
                    is_bull = (c > e200[i] or c > e50[i]) and (slope[i] >= -0.01)
                    is_bear = (c < e200[i] or c < e50[i]) and (slope[i] <= 0.01)
                    
                    if ema_align:
                        is_bull = is_bull and (e20[i] >= e50[i])
                        is_bear = is_bear and (e20[i] <= e50[i])
                        
                    rsi_buy = (40 <= rsi[i] <= 62)
                    rsi_sell = (38 <= rsi[i] <= 60)
                    
                    sl_dist = max(atr[i] * 1.8, min_pips * pip_val)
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
        tot_t += t
        tot_w += w
        tot_pnl += pnl
        tot_pos += sum(x for x in trades if x > 0)
        tot_neg += abs(sum(x for x in trades if x < 0))
        
    wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
    pf = (tot_pos / tot_neg) if tot_neg > 0 else 999.0
    return f"{label:7s}: {tot_t:3d}戦 {tot_w:2d}勝 {tot_t-tot_w:2d}敗 (勝率: {wr:4.1f}%) | 損益: {tot_pnl:+8.1f}円 | PF: {pf:4.2f}"

periods = [
    (800, "2ヶ月"),
    (2200, "6ヶ月"),
    (4400, "12ヶ月"),
    (8800, "24ヶ月")
]

configs = [
    ("【現行ベースライン (TP 1.5R)】", False, 1.5, {}),
    ("【パターンA: EMA20/50整列 (TP 1.5R)】", True, 1.5, {}),
    ("【パターンB: EMA20/50整列 (TP 1.4R)】", True, 1.4, {}),
    ("【パターンC: TP 1.4R (現行エントリー条件のまま)】", False, 1.4, {}),
    ("【パターンD: USD系ADX=24 (TP 1.4R)】", False, 1.4, {'EUR/USD': 24.0, 'GBP/USD': 24.0}),
    ("【パターンE: USD系ADX=24 + EMA整列 (TP 1.4R)】", True, 1.4, {'EUR/USD': 24.0, 'GBP/USD': 24.0}),
]

for title, ema_a, tp_m, adx_d in configs:
    print(f"\n{title}")
    for bars, lbl in periods:
        res = eval_period(bars, lbl, ema_align=ema_a, tp_mult=tp_m, adx_dict=adx_d)
        print("  " + res)
