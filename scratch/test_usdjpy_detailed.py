import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

# Test USD/JPY across multiple lookbacks and params
SUPPORTED_PAIRS['USD/JPY'] = {
    'ticker': 'USDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'USD',
    'name': '米ドル/円', 'sl_multiplier': 1.5, 'min_pips': 15, 'adx_threshold': 24.0,
    'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'
}

for lb in [400, 700]:
    print(f"\n--- Lookback {lb} ---")
    for adx in [20.0, 22.0, 24.0, 25.0]:
        res = run_backtest('USD/JPY', timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=lb, adx_threshold=adx)
        print(f"USD/JPY (ADX {adx:4.1f}): {res['total_trades']:2d} trades {res['win_count']}W {res['loss_count']}L ({res['win_rate']}%) | {res['net_pnl']:+8.1f} JPY | PF: {res['profit_factor']}")
