import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
from trading_engine import run_backtest, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']

periods = [
    (800, "2ヶ月"),
    (2200, "6ヶ月"),
    (4400, "12ヶ月"),
    (8800, "24ヶ月")
]

print("=== OPTION A VERIFICATION ===")
for lookback, label in periods:
    tot_trades = 0
    tot_wins = 0
    tot_losses = 0
    tot_pnl = 0.0
    tot_pos = 0.0
    tot_neg = 0.0
    
    pair_summaries = []
    for p in pairs:
        res = run_backtest(p, timeframe='1h', lookback=lookback, risk_pct=1.5)
        t = res['total_trades']
        w = res['win_count']
        l = res['loss_count']
        wr = res['win_rate']
        pnl = res['net_pnl']
        pf = res['profit_factor']
        
        tot_trades += t
        tot_wins += w
        tot_losses += l
        tot_pnl += pnl
        
        pos_pnl = sum(tr['pnl_jpy'] for tr in res['trades'] if tr.get('pnl_jpy', 0) > 0)
        neg_pnl = abs(sum(tr['pnl_jpy'] for tr in res['trades'] if tr.get('pnl_jpy', 0) < 0))
        tot_pos += pos_pnl
        tot_neg += neg_pnl
        
        pair_summaries.append(f"  {p:8s}: {t:2d}戦 {w:2d}勝 {l:2d}敗 ({wr:4.1f}%) | 損益: {pnl:+8.1f}円 | PF: {pf}")
        
    overall_wr = (tot_wins / tot_trades * 100) if tot_trades > 0 else 0
    overall_pf = round(tot_pos / tot_neg, 2) if tot_neg > 0 else 999.0
    roi = round((tot_pnl / 100000.0) * 100, 1)
    
    print(f"\n【{label} (直近{lookback:,}本)】: {tot_trades:3d}戦 {tot_wins:2d}勝 {tot_losses:2d}敗 | 勝率: {overall_wr:4.1f}% | 純損益: {tot_pnl:+8.1f}円 (+{roi}%) | PF: {overall_pf}")
    for s in pair_summaries:
        print(s)
