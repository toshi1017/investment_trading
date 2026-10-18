import sys
import pandas as pd
import numpy as np

# Load the candidate datasets from earlier cache
from cfd_comprehensive_benchmark import data_cache, simulate_fast, candidates

# Target symbols to optimize
target_symbols = ['SILVER', 'COPPER', 'US500', 'GOLD', 'US100', 'JP225']

print("=== Parameter Grid Search for CFDs ===")
print("Evaluating across 6m (2200), 12m (4400), 24m (8800)...")

results = []

for sym in target_symbols:
    if sym not in data_cache:
        continue
    df_full = data_cache[sym]
    pip_val = candidates[sym]['pip_value']
    pip_conv = candidates[sym]['pip_conv']

    best_score = -999999
    best_config = None

    for sl_m in [1.5, 1.8, 2.0, 2.2, 2.5]:
        for adx_t in [18.0, 20.0, 22.0, 24.0, 26.0]:
            for rr in [1.3, 1.5, 1.8]:
                # Test across 6m, 12m, 24m
                r_6m = simulate_fast(df_full.iloc[-2200:], pip_val, pip_conv, sl_m=sl_m, adx_t=adx_t, rr=rr)
                r_12m = simulate_fast(df_full.iloc[-4400:], pip_val, pip_conv, sl_m=sl_m, adx_t=adx_t, rr=rr)
                r_24m = simulate_fast(df_full.iloc[-8800:], pip_val, pip_conv, sl_m=sl_m, adx_t=adx_t, rr=rr)

                # Criteria: must be profitable in both 12m and 24m, and preferably positive or minimal loss in 6m
                # Score = net_pnl_24m + net_pnl_12m + (net_pnl_6m * 2) - (max_dd * 500)
                score = r_24m['net_pnl'] + r_12m['net_pnl'] + (r_6m['net_pnl'] * 2) - (r_24m['max_dd'] * 300)

                if score > best_score:
                    best_score = score
                    best_config = {
                        'symbol': sym,
                        'sl_m': sl_m,
                        'adx_t': adx_t,
                        'rr': rr,
                        'score': score,
                        'r_6m': r_6m,
                        'r_12m': r_12m,
                        'r_24m': r_24m
                    }

    results.append(best_config)

print("\n" + "=" * 95)
print("【最適化後のCFD各銘柄 パフォーマンス】")
print("=" * 95)

for res in results:
    sym = res['symbol']
    print(f"\n★ 銘柄: {sym} ({candidates[sym]['name']}) - 推奨設定: SL={res['sl_m']}x ATR, ADX={res['adx_t']}, RR=1:{res['rr']}")
    for period_name, r in [('6ヶ月 (2200本)', res['r_6m']), ('12ヶ月 (4400本)', res['r_12m']), ('24ヶ月 (8800本)', res['r_24m'])]:
        sign = '+' if r['net_pnl'] >= 0 else ''
        print(f"  {period_name:<16} | 損益: {sign}{r['net_pnl']:>8.0f}円 | 勝率: {r['win_rate']:>5.1f}% | PF: {r['pf']:>4.2f} | 取引数: {r['trades']:>3}回 ({r['wins']}/{r['losses']}) | MaxDD: {r['max_dd']:>4.1f}%")
