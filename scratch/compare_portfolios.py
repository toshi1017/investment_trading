import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yfinance as yf
import pandas as pd
from evaluate_candidate_pairs import CANDIDATE_PAIRS, test_pair

print("Testing Portfolios (Lookback: 700 bars, 1h timeframe)...")

# Portfolio 1: Original 5
orig_pairs = ['USD/JPY', 'EUR/USD', 'AUD/JPY', 'EUR/JPY', 'MXN/JPY']

# Portfolio 2: Major Currency Synergy 5 (Domestic popular + High Technical adherence)
# USD/JPY, EUR/USD, GBP/USD, AUD/USD, USD/CAD
synergy_5_A = ['USD/JPY', 'EUR/USD', 'GBP/USD', 'AUD/USD', 'USD/CAD']

# Portfolio 3: Top Performance 5
# EUR/USD, NZD/USD, USD/CAD, USD/CHF, AUD/JPY
synergy_5_B = ['EUR/USD', 'NZD/USD', 'USD/CAD', 'USD/CHF', 'AUD/JPY']

def eval_portfolio(name, pairs):
    tot_pnl = 0.0
    tot_wins = 0
    tot_trades = 0
    print(f"\n==========================================")
    print(f"■ {name}")
    print(f"==========================================")
    for sym in pairs:
        res = test_pair(sym, CANDIDATE_PAIRS[sym], lookback=700)
        tot_pnl += res['net_pnl']
        tot_wins += res['wins']
        tot_trades += res['trades']
        print(f"  {sym:8} : {res['net_pnl']:+8.0f} 円 | 勝率 {res['win_rate']:5.1f}% | PF {res['pf']:4.2f} | {res['trades']}戦{res['wins']}勝")
    
    wr = round(tot_wins / tot_trades * 100, 1) if tot_trades > 0 else 0.0
    roi = round((tot_pnl / 100000.0) * 100, 1)
    print(f"  ----------------------------------------")
    print(f"  合計純損益: {tot_pnl:+8.0f} 円 (ROI: {roi:+.1f}%) | 勝率 {wr}% ({tot_trades}戦{tot_wins}勝)")
    return tot_pnl, roi, wr, tot_trades

eval_portfolio("従来ポートフォリオ (初期5銘柄: USD/JPY, EUR/USD, AUD/JPY, EUR/JPY, MXN/JPY)", orig_pairs)
eval_portfolio("推奨案A: 王道ドルストレート中心 (USD/JPY, EUR/USD, GBP/USD, AUD/USD, USD/CAD)", synergy_5_A)
eval_portfolio("推奨案B: 最高パフォーマンス5銘柄 (EUR/USD, NZD/USD, USD/CAD, USD/CHF, AUD/JPY)", synergy_5_B)
