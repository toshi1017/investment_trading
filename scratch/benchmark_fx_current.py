import sys
import os
sys.path.append(os.path.abspath('.'))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import pandas as pd
from trading_engine import run_backtest, SUPPORTED_PAIRS

fx_current = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']

print("=== 1. Current 4 FX Pairs Backtest (Various Lookbacks) ===")
lookbacks = [
    ('3 Months (~500 bars)', 500),
    ('6 Months (~1000 bars)', 1000),
    ('12 Months (~2000 bars)', 2000),
    ('24 Months (~4000 bars)', 4000)
]

results = []

for sym in fx_current:
    for lb_label, lb in lookbacks:
        try:
            bt = run_backtest(sym, timeframe='1h', lookback=lb)
            results.append({
                'symbol': sym,
                'period': lb_label,
                'trades': bt['total_trades'],
                'win_rate': bt['win_rate'],
                'profit_factor': bt['profit_factor'],
                'net_pnl': bt['net_pnl'],
                'final_balance': bt['final_balance'],
                'max_dd': bt['max_drawdown_pct']
            })
        except Exception as e:
            print(f"Error {sym} {lb_label}: {e}")

df_res = pd.DataFrame(results)
print(df_res.to_string(index=False))

# Aggregate summary per symbol across periods
print("\n=== Aggregate Summary per FX Pair ===")
for sym in fx_current:
    sub = df_res[df_res['symbol'] == sym]
    avg_win = sub['win_rate'].mean()
    total_pnl_24m = sub[sub['period'].str.contains('24 Months')]['net_pnl'].values
    pnl_24m_str = f"¥{total_pnl_24m[0]:,}" if len(total_pnl_24m) > 0 else "N/A"
    avg_pf = sub['profit_factor'].mean()
    print(f"[{sym}] 24M PnL: {pnl_24m_str} | Avg WinRate: {avg_win:.1f}% | Avg PF: {avg_pf:.2f}")
