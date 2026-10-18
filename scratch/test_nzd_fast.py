import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

# Let's test what happens if NZD/USD uses ADX 24.0 or 25.0
print("=== Testing NZD/USD across ADX thresholds for 2200 and 4400 bars ===")
for adx in [20.0, 22.0, 24.0, 25.0, 26.0]:
    r6 = run_backtest('NZD/USD', '1h', 100000.0, 1.5, 2200, adx_threshold=adx)
    r12 = run_backtest('NZD/USD', '1h', 100000.0, 1.5, 4400, adx_threshold=adx)
    r2 = run_backtest('NZD/USD', '1h', 100000.0, 1.5, 700, adx_threshold=adx)
    print(f"ADX {adx:4.1f} | 2M: {r2['win_rate']:4.1f}% {r2['net_pnl']:+7.1f}円 | 6M: {r6['win_rate']:4.1f}% {r6['net_pnl']:+8.1f}円 ({r6['total_trades']}t) | 12M: {r12['win_rate']:4.1f}% {r12['net_pnl']:+8.1f}円 ({r12['total_trades']}t)")
