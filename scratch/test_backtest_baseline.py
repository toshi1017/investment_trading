import sys
import os
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import run_backtest

sys.stdout.reconfigure(encoding='utf-8')

for pair in ['AUD/JPY', 'EUR/USD', 'CAD/JPY', 'GBP/USD']:
    res = run_backtest(pair, lookback=500)
    print(f"\n[{pair}] Baseline (lookback=500):")
    print(f"  Trades: {res['total_trades']}, Win Rate: {res['win_rate']}%, Net PnL: {res['net_pnl']:+,.0f}円, PF: {res['profit_factor']}")
