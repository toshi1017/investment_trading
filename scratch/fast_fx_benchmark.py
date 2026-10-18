import sys
import os
sys.path.append(os.path.abspath('.'))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import pandas as pd
from trading_engine import run_backtest, SUPPORTED_PAIRS

fx_current = ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']

print("=== Benchmarking FX Pairs (Lookback: 400 bars & 800 bars) ===", flush=True)

results = []
for sym in fx_current:
    print(f"Testing {sym}...", end="", flush=True)
    for lb_label, lb in [('400 bars (~2-3 months)', 400), ('800 bars (~5-6 months)', 800)]:
        try:
            bt = run_backtest(sym, timeframe='1h', lookback=lb)
            print(f" [{lb_label}: WinRate {bt['win_rate']}%, PnL ¥{bt['net_pnl']:,}, Trades {bt['total_trades']}]", end="", flush=True)
            results.append({
                'symbol': sym,
                'period': lb_label,
                'trades': bt['total_trades'],
                'win_rate': bt['win_rate'],
                'profit_factor': bt['profit_factor'],
                'net_pnl': bt['net_pnl'],
                'max_dd': bt['max_drawdown_pct']
            })
        except Exception as e:
            print(f" [Err {lb_label}: {e}]", end="", flush=True)
    print("", flush=True)

df_res = pd.DataFrame(results)
print("\n" + df_res.to_string(index=False), flush=True)
