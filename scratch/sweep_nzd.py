import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

print("=== NZD/USD Parameter Sweep for 2200 bars (6m) & 4400 bars (12m) ===")
for adx in [18.0, 20.0, 22.0, 24.0, 25.0, 26.0, 28.0]:
    for sl_m in [1.5, 1.8, 2.0]:
        SUPPORTED_PAIRS['NZD/USD']['adx_threshold'] = adx
        SUPPORTED_PAIRS['NZD/USD']['sl_multiplier'] = sl_m
        r6 = run_backtest('NZD/USD', '1h', 100000.0, 1.5, 2200)
        r12 = run_backtest('NZD/USD', '1h', 100000.0, 1.5, 4400)
        if r6['net_pnl'] > -5000 or r12['net_pnl'] > 0:
            print(f"ADX {adx:4.1f} | SL {sl_m:3.1f} || 6M: {r6['total_trades']:2d}t ({r6['win_count']}W {r6['loss_count']}L, {r6['win_rate']:4.1f}%) {r6['net_pnl']:+8.1f}円 PF:{r6['profit_factor']:4.2f} || 12M: {r12['total_trades']:2d}t ({r12['win_count']}W {r12['loss_count']}L, {r12['win_rate']:4.1f}%) {r12['net_pnl']:+8.1f}円 PF:{r12['profit_factor']:4.2f}")
