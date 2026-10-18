import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest

# Run EUR/USD with lookback 4400
res = run_backtest('EUR/USD', timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=4400)
trades = res['trades']
print(f"res['net_pnl']: {res['net_pnl']}")
sum_trades = sum(t['pnl_jpy'] for t in trades)
print(f"sum(t['pnl_jpy']): {sum_trades}")
print(f"res['final_balance']: {res['final_balance']}")
print(f"Diff: {res['net_pnl'] - sum_trades}")

# Let's inspect the equity curve and each trade
b = 100000.0
for idx, t in enumerate(trades):
    b += t['pnl_jpy']
print(f"Reconstructed final balance from trades: {b}")
