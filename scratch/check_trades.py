import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest

res = run_backtest('EUR/USD', '1h', 100000.0, 1.5, 4400)
trades = res['trades']
print(f"Total trades: {len(trades)}")
print(f"Final balance: {res['final_balance']}")
print(f"Net pnl: {res['net_pnl']}")
print(f"Sum trades pnl: {sum(t['pnl_jpy'] for t in trades)}")

for i, t in enumerate(trades[:10]):
    print(f"Trade {i:2d}: entry={t['entry_time']} exit={t['exit_time']} type={t['type']} units={t['units']} pnl={t['pnl_jpy']} reason={t['exit_reason']}")
