import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evaluate_candidate_pairs import CANDIDATE_PAIRS, test_pair

plan_d = ['NZD/USD', 'USD/CAD', 'EUR/USD', 'AUD/JPY', 'GBP/USD']

tot_pnl = 0.0
tot_wins = 0
tot_trades = 0
tot_profit = 0.0
tot_loss = 0.0

print("=== 案D (Plan D) バックテスト結果 (700本 / 1時間足 / 資金10万円 / リスク1.5%) ===")
for sym in plan_d:
    res = test_pair(sym, CANDIDATE_PAIRS[sym], lookback=700)
    tot_pnl += res['net_pnl']
    tot_wins += res['wins']
    tot_trades += res['trades']
    print(f"  {sym:8} : {res['net_pnl']:+8.0f} 円 | 勝率 {res['win_rate']:5.1f}% | PF {res['pf']:4.2f} | {res['trades']}戦 {res['wins']}勝 {res['losses']}敗")

wr = round(tot_wins / tot_trades * 100, 1) if tot_trades > 0 else 0.0
roi = round((tot_pnl / 100000.0) * 100, 1)
print("-" * 55)
print(f"  全5銘柄合計: {tot_pnl:+8.0f} 円 (ROI: {roi:+.1f}%) | 勝率 {wr}% ({tot_trades}戦 {tot_wins}勝 {tot_trades - tot_wins}敗)")
