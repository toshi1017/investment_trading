import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS, fetch_pair_data, compute_indicators
import yfinance as yf
import pandas as pd

print("=== 1. GBP/USD with run_backtest across different ADX thresholds ===")
for adx in [18.0, 20.0, 22.0, 24.0, 25.0, 26.0, 28.0]:
    res = run_backtest('GBP/USD', timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=700, adx_threshold=adx)
    print(f"GBP/USD (ADX {adx:4.1f}): {res['total_trades']:2d}戦 {res['win_count']:2d}勝{res['loss_count']:2d}敗 (勝率 {res['win_rate']:4.1f}%) | 損益: {res['net_pnl']:+8.1f}円 | PF: {res['profit_factor']:4.2f}")

print("\n=== 2. Testing USD/CHF as alternative ===")
# Add USD/CHF temporarily to test with run_backtest
from copy import deepcopy
test_pairs = {
    'USD/CHF': {'ticker': 'USDCHF=X', 'pip_value': 0.0001, 'quote_currency': 'CHF', 'base_currency': 'USD', 'name': '米ドル/スイスフラン', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'USD/JPY': {'ticker': 'USDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'USD', 'name': '米ドル/円', 'sl_multiplier': 1.8, 'min_pips': 20, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'CHF/JPY': {'ticker': 'CHFJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'CHF', 'name': 'スイスフラン/円', 'sl_multiplier': 2.0, 'min_pips': 25, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'AUD/USD': {'ticker': 'AUDUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'AUD', 'name': '豪ドル/米ドル', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
}

for sym, info in test_pairs.items():
    SUPPORTED_PAIRS[sym] = info
    for adx in [18.0, 20.0, 22.0, 24.0]:
        try:
            res = run_backtest(sym, timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=700, adx_threshold=adx)
            print(f"{sym:8} (ADX {adx:4.1f}): {res['total_trades']:2d}戦 {res['win_count']:2d}勝{res['loss_count']:2d}敗 (勝率 {res['win_rate']:4.1f}%) | 損益: {res['net_pnl']:+8.1f}円 | PF: {res['profit_factor']:4.2f}")
        except Exception as e:
            print(f"{sym:8}: Error {e}")
