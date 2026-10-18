import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']
dfs = {p: compute_indicators(fetch_pair_data(p, timeframe='1h', limit=4400)) for p in pairs}

def run_pair_details(tp_m=1.5):
    for lb, name in [(700, "2ヶ月"), (2200, "6ヶ月"), (4400, "12ヶ月")]:
        print(f"\n=== {name} (Fresh Cross Only, TP={tp_m}R) ===")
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
                    adx = float(bar['adx'])
                    if adx >= target_adx:
                        c_p = float(bar['Close'])
                        e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
                        slope = float(bar['ema_50_slope'])
                        rsi = float(bar['rsi'])
                        m, s = float(bar['macd_line']), float(bar['macd_signal'])
                        pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
                        
                        cross_up = (pm <= ps) and (m > s)
                        cross_down = (pm >= ps) and (m < s)
                        
                        sl_dist = max(float(bar['atr']) * sl_mult, min_pips * pip_val)
                        tp_dist = sl_dist * tp_m
                        max_loss = balance * 0.015
                        units = max(1000, int((max_loss / (sl_dist * pip_conv)) // 1000) * 1000)
                        
                        if cross_up and (c_p > e200 or c_p > e50) and slope >= -0.01 and (40 <= rsi <= 62):
                            active_pos = {'type': 'BUY', 'entry_p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'units': units}
                        elif cross_down and (c_p < e200 or c_p < e50) and slope <= 0.01 and (38 <= rsi <= 60):
                            active_pos = {'type': 'SELL', 'entry_p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'units': units}
                            
            t_cnt = len(trades)
            w_cnt = sum(1 for x in trades if x > 0)
            l_cnt = t_cnt - w_cnt
            pnl = sum(trades)
            pos = sum(x for x in trades if x > 0)
            neg = abs(sum(x for x in trades if x < 0))
            pf = round(pos / neg, 2) if neg > 0 else 999.0
            wr = round(w_cnt / t_cnt * 100, 1) if t_cnt > 0 else 0
            print(f"  {pair:8s}: {t_cnt:2d}戦 {w_cnt:2d}勝 {l_cnt:2d}敗 ({wr:4.1f}%) | {pnl:+7.1f} JPY | PF: {pf:4.2f}")
            tot_t += t_cnt
            tot_w += w_cnt
            tot_pnl += pnl
            tot_pos += pos
            tot_neg += neg
            
        overall_wr = round(tot_w / tot_t * 100, 1) if tot_t > 0 else 0
        overall_pf = round(tot_pos / tot_neg, 2) if tot_neg > 0 else 999.0
        print(f" >> 合計: {tot_t}戦 {tot_w}勝 {tot_t-tot_w}敗 (勝率: {overall_wr}%) | 純損益: {tot_pnl:+,.1f} JPY | PF: {overall_pf}")

run_pair_details(1.5)
