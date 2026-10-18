import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest

res = run_backtest('EUR/USD', timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=4400)
eq = res['equity_curve']
trades = res['trades']

print("Equity start:", eq[0])
print("Equity end:", eq[-1])
print("Final balance returned:", res['final_balance'])
print("Total trades:", len(trades))

# Check when balance changes in eq
last_b = 100000.0
trade_idx = 0
for point in eq:
    curr_b = point['balance']
    if curr_b != last_b:
        t = trades[trade_idx]
        print(f"Trade {trade_idx}: pnl_jpy={t['pnl_jpy']}, balance changed by {curr_b - last_b:.1f}, new balance={curr_b}")
        last_b = curr_b
        trade_idx += 1
print(f"Total trade events logged: {trade_idx} / {len(trades)}")
print(f"Last balance from eq loop: {last_b}")
