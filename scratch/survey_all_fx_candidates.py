import sys
import os
sys.path.append(os.path.abspath('.'))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import pandas as pd
from trading_engine import run_backtest, SUPPORTED_PAIRS

candidates = [
    # Tested
    ('GBP/USD', 'GBPUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('AUD/JPY', 'AUDJPY=X', 0.01, 'JPY', 20.0, 2.0, 25),
    ('EUR/USD', 'EURUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('CAD/JPY', 'CADJPY=X', 0.01, 'JPY', 22.0, 1.8, 20),
    # New Candidates
    ('USD/JPY', 'USDJPY=X', 0.01, 'JPY', 24.0, 1.8, 20),
    ('EUR/JPY', 'EURJPY=X', 0.01, 'JPY', 22.0, 1.8, 20),
    ('AUD/USD', 'AUDUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('NZD/USD', 'NZDUSD=X', 0.0001, 'USD', 24.0, 2.0, 18),
    ('USD/CAD', 'USDCAD=X', 0.0001, 'CAD', 24.0, 2.0, 15),
]

# Temporarily register candidates in SUPPORTED_PAIRS for backtesting
for name, ticker, pip_val, quote, adx, sl_m, min_p in candidates:
    if name not in SUPPORTED_PAIRS:
        SUPPORTED_PAIRS[name] = {
            'ticker': ticker, 'pip_value': pip_val, 'quote_currency': quote,
            'base_currency': name.split('/')[0], 'name': name,
            'sl_multiplier': sl_m, 'min_pips': min_p, 'adx_threshold': adx,
            'asset_type': 'forex', 'decimals': 3 if quote == 'JPY' else 5,
            'leverage': 25.0, 'unit_name': '通貨'
        }

print("=== Evaluating All Candidate FX Pairs (1500 bars / ~1 year) ===", flush=True)
results = []
for name, ticker, pip_val, quote, adx, sl_m, min_p in candidates:
    try:
        bt = run_backtest(name, timeframe='1h', lookback=1500)
        results.append({
            'pair': name,
            'trades': bt['total_trades'],
            'win_rate': bt['win_rate'],
            'pnl': bt['net_pnl'],
            'pf': bt['profit_factor'],
            'max_dd': bt['max_drawdown_pct']
        })
        print(f"[{name}] Trades: {bt['total_trades']}, WinRate: {bt['win_rate']}%, PnL: ¥{bt['net_pnl']:,}, PF: {bt['profit_factor']}", flush=True)
    except Exception as e:
        print(f"[{name}] Error: {e}", flush=True)

df = pd.DataFrame(results).sort_values(by='pnl', ascending=False)
print("\n=== Ranking by 1-Year PnL ===")
print(df.to_string(index=False))
