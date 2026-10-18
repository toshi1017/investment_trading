import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pandas as pd
from trading_engine import SUPPORTED_PAIRS, run_backtest

# Ensure stdout handles UTF-8
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

cfd_symbols = ['SILVER', 'US100', 'US500', 'GOLD', 'JP225']
lookbacks = [
    (700, "2ヶ月 (700本)"),
    (2200, "6ヶ月 (2200本)"),
    (4400, "12ヶ月 (4400本)"),
    (8800, "24ヶ月 (8800本)")
]

print("================================================================================")
print("CFD 5銘柄の期間別バックテスト検証（現状のパラメータ）")
print("================================================================================")

for lookback, label in lookbacks:
    print(f"\n--- 検証期間: {label} ---")
    print(f"{'銘柄':<8} | {'損益(円)':<10} | {'勝率':<8} | {'PF':<6} | {'取引数':<7} | {'勝/負':<8} | {'MaxDD':<7}")
    print("-" * 70)
    for sym in cfd_symbols:
        try:
            res = run_backtest(sym, timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=lookback, adx_threshold=None)
            pnl_sign = '+' if res['net_pnl'] >= 0 else ''
            print(f"{sym:<8} | {pnl_sign}{res['net_pnl']:>8.0f}円 | {res['win_rate']:>6.1f}% | {res['profit_factor']:>5.2f} | {res['total_trades']:>5}回 | {res['win_count']}/{res['loss_count']:<6} | {res['max_drawdown_pct']:>5.1f}%")
        except Exception as e:
            print(f"{sym:<8} | ERROR: {e}")
