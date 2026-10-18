import sys
import os
import pandas as pd
import numpy as np

from cfd_comprehensive_benchmark import data_cache, simulate_fast, candidates

# Proposed Top 5 CFD Portfolio
top5_cfd_config = {
    'SILVER': {'sl_m': 2.0, 'adx_t': 18.0, 'rr': 1.8},
    'COPPER': {'sl_m': 1.5, 'adx_t': 20.0, 'rr': 1.8},
    'US500':  {'sl_m': 2.2, 'adx_t': 24.0, 'rr': 1.8},
    'GOLD':   {'sl_m': 2.2, 'adx_t': 18.0, 'rr': 1.8},
    'US100':  {'sl_m': 2.2, 'adx_t': 26.0, 'rr': 1.8},
}

periods = [
    (700, "2ヶ月 (700本)"),
    (2200, "6ヶ月 (2200本)"),
    (4400, "12ヶ月 (4400本)"),
    (8800, "24ヶ月 (8800本)")
]

print("=======================================================================================")
print("【新CFD厳選5銘柄（SILVER, COPPER, US500, GOLD, US100）全期間ストレステスト】")
print("=======================================================================================")

for bars, label in periods:
    print(f"\n■ 検証期間: {label}")
    print(f"{'銘柄':<8} | {'純損益(円)':<11} | {'勝率':<8} | {'PF':<6} | {'取引数':<6} | {'勝/負':<6} | {'MaxDD':<7}")
    print("-" * 72)
    tot_pnl = 0.0
    tot_wins = 0
    tot_trades = 0
    for sym, cfg in top5_cfd_config.items():
        df_full = data_cache[sym]
        df_sub = df_full.iloc[-bars:] if len(df_full) >= bars else df_full
        res = simulate_fast(
            df_sub,
            pip_val=candidates[sym]['pip_value'],
            pip_conv=candidates[sym]['pip_conv'],
            sl_m=cfg['sl_m'],
            adx_t=cfg['adx_t'],
            rr=cfg['rr'],
            rsi_4h_guard=True
        )
        sign = '+' if res['net_pnl'] >= 0 else ''
        print(f"{sym:<8} | {sign}{res['net_pnl']:>9.0f}円 | {res['win_rate']:>6.1f}% | {res['pf']:>5.2f} | {res['trades']:>4}回 | {res['wins']}/{res['losses']:<4} | {res['max_dd']:>5.1f}%")
        tot_pnl += res['net_pnl']
        tot_wins += res['wins']
        tot_trades += res['trades']

    overall_wr = (tot_wins / tot_trades * 100) if tot_trades > 0 else 0.0
    tot_sign = '+' if tot_pnl >= 0 else ''
    print("-" * 72)
    print(f"★ 5銘柄合計損益: {tot_sign}{tot_pnl:>9.0f}円 | 全体勝率: {overall_wr:>5.1f}% ({tot_wins}/{tot_trades}勝) | 資金増加率: {tot_sign}{(tot_pnl/1000):.1f}%")
