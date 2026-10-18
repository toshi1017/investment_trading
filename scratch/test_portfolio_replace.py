import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

# Test 1: Replace GBP/USD with USD/JPY (ADX 24.0, SL 1.5)
fx_with_usdjpy = {
    'EUR/USD': {'ticker': 'EURUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'EUR', 'name': 'ユーロ/米ドル', 'sl_multiplier': 1.5, 'min_pips': 15, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'USD/JPY': {'ticker': 'USDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'USD', 'name': '米ドル/円', 'sl_multiplier': 1.5, 'min_pips': 15, 'adx_threshold': 24.0, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'USD/CAD': {'ticker': 'USDCAD=X', 'pip_value': 0.0001, 'quote_currency': 'CAD', 'base_currency': 'USD', 'name': '米ドル/カナダドル', 'sl_multiplier': 2.0, 'min_pips': 15, 'adx_threshold': 24.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'NZD/USD': {'ticker': 'NZDUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'NZD', 'name': 'NZドル/米ドル', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 18.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'AUD/JPY': {'ticker': 'AUDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'AUD', 'name': '豪ドル/円', 'sl_multiplier': 2.0, 'min_pips': 25, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
}

SUPPORTED_PAIRS.clear()
SUPPORTED_PAIRS.update(fx_with_usdjpy)

tot_pnl = 0.0
tot_trades = 0
tot_wins = 0
tot_losses = 0
tot_profit = 0.0
tot_loss = 0.0

print("=== Portfolio: Replace GBP/USD with USD/JPY ===")
for sym, info in fx_with_usdjpy.items():
    res = run_backtest(sym, timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=700)
    print(f"{sym:8}: {res['total_trades']:2d}戦 {res['win_count']}勝 {res['loss_count']}敗 (勝率 {res['win_rate']}%) | 損益: {res['net_pnl']:+8.1f}円 | PF: {res['profit_factor']}")
    tot_pnl += res['net_pnl']
    tot_trades += res['total_trades']
    tot_wins += res['win_count']
    tot_losses += res['loss_count']
    tot_profit += sum(t['pnl_jpy'] for t in res['trades'] if t['pnl_jpy'] > 0)
    tot_loss += abs(sum(t['pnl_jpy'] for t in res['trades'] if t['pnl_jpy'] < 0))

wr = round(tot_wins / tot_trades * 100, 1)
pf = round(tot_profit / tot_loss, 2)
print("-" * 50)
print(f"合計: {tot_trades}戦 {tot_wins}勝 {tot_losses}敗 (勝率 {wr}%) | 純損益: {tot_pnl:+8.1f}円 | PF: {pf}")
