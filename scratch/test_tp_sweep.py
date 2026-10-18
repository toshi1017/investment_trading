import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

pairs = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']

dfs = {p: compute_indicators(fetch_pair_data(p, timeframe='1h', limit=4400)) for p in pairs}

def test_period(lb, tp_mult=1.5):
    tot_trades = 0
    tot_wins = 0
    tot_losses = 0
    tot_pnl = 0.0
    tot_pos = 0.0
    tot_neg = 0.0
    
    pair_results = {}
    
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
                c_price = float(bar['Close'])
                ema_50 = float(bar['ema_50'])
                ema_200 = float(bar['ema_200'])
                ema_slope = float(bar['ema_50_slope']) if not pd.isna(bar['ema_50_slope']) else 0.0
                macd = float(bar['macd_line'])
                macd_sig = float(bar['macd_signal'])
                macd_hist = float(bar['macd_hist'])
                prev_macd = float(prev['macd_line'])
                prev_sig = float(prev['macd_signal'])
                prev_hist = float(prev['macd_hist'])
                rsi = float(bar['rsi'])
                atr = float(bar['atr']) if not pd.isna(bar['atr']) else (p * 0.005)
                adx = float(bar['adx']) if not pd.isna(bar['adx']) else 25.0
                
                has_trend = (adx >= target_adx)
                macd_up = (prev_macd <= prev_sig) and (macd > macd_sig) or ((macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0))
                macd_down = (prev_macd >= prev_sig) and (macd < macd_sig) or ((macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0))
                is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
                is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)
                
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * tp_mult
                max_loss = balance * 0.015
                units = max(1000, int((max_loss / (sl_dist * pip_conv)) // 1000) * 1000)
                
                if has_trend and is_bull and macd_up and (40 <= rsi <= 62):
                    active_pos = {'type': 'BUY', 'entry_p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'units': units}
                elif has_trend and is_bear and macd_down and (38 <= rsi <= 60):
                    active_pos = {'type': 'SELL', 'entry_p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'units': units}
                    
        t_cnt = len(trades)
        w_cnt = sum(1 for x in trades if x > 0)
        l_cnt = t_cnt - w_cnt
        pnl = sum(trades)
        pos = sum(x for x in trades if x > 0)
        neg = abs(sum(x for x in trades if x < 0))
        pf = round(pos / neg, 2) if neg > 0 else 999.0
        wr = round(w_cnt / t_cnt * 100, 1) if t_cnt > 0 else 0
        pair_results[pair] = {'trades': t_cnt, 'w': w_cnt, 'l': l_cnt, 'wr': wr, 'pnl': round(pnl, 1), 'pf': pf}
        tot_trades += t_cnt
        tot_wins += w_cnt
        tot_losses += l_cnt
        tot_pnl += pnl
        tot_pos += pos
        tot_neg += neg
        
    overall_wr = round(tot_wins / tot_trades * 100, 1) if tot_trades > 0 else 0
    overall_pf = round(tot_pos / tot_neg, 2) if tot_neg > 0 else 999.0
    return tot_trades, tot_wins, tot_losses, overall_wr, round(tot_pnl, 1), overall_pf, pair_results

for tp_m in [1.5, 1.6, 1.7, 1.8]:
    print(f"\n====================== TP Multiplier = {tp_m}R ======================")
    for lb, name in [(700, "2ヶ月 (700本)"), (2200, "6ヶ月 (2,200本)"), (4400, "12ヶ月 (4,400本)")]:
        t, w, l, wr, pnl, pf, pairs_res = test_period(lb, tp_mult=tp_m)
        print(f"{name:15s} | Trades: {t:3d} (勝:{w:3d} 負:{l:3d}) | 勝率: {wr:4.1f}% | 純損益: {pnl:+9.1f} JPY | PF: {pf:4.2f}")
        for p, r in pairs_res.items():
            print(f"   {p:8s}: {r['trades']:2d}t ({r['w']:2d}W {r['l']:2d}L, {r['wr']:4.1f}%) | {r['pnl']:+7.1f} JPY | PF: {r['pf']}")
