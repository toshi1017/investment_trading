import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS, run_backtest

# Let's inspect 8,800 bars (24 months) breakdown for the 4 pairs
forex_pairs = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']
print("Forex pairs:", forex_pairs)

for sym in forex_pairs:
    res = run_backtest(sym, timeframe='1h', lookback=8800, risk_pct=1.5)
    print(f"{sym:8s}: {res['total_trades']:3d}戦 {res['win_count']:2d}勝 {res['loss_count']:2d}敗 (勝率: {res['win_rate']:4.1f}%) | 損益: {res['net_pnl']:+8.1f}円 | PF: {res['profit_factor']}")

