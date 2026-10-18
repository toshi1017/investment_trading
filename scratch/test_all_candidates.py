import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS
import yfinance as yf
import pandas as pd

candidate_definitions = [
    # symbol, ticker, pip_value, quote_currency, base_currency, name, sl_mult, min_pips, asset_type, decimals
    ('USD/JPY', 'USDJPY=X', 0.01, 'JPY', 'USD', '米ドル/円', 1.5, 15, 'forex', 3),
    ('USD/JPY_wide', 'USDJPY=X', 0.01, 'JPY', 'USD', '米ドル/円(SL2.0)', 2.0, 20, 'forex', 3),
    ('EUR/JPY', 'EURJPY=X', 0.01, 'JPY', 'EUR', 'ユーロ/円', 2.0, 25, 'forex', 3),
    ('NZD/JPY', 'NZDJPY=X', 0.01, 'JPY', 'NZD', 'NZドル/円', 2.0, 25, 'forex', 3),
    ('CAD/JPY', 'CADJPY=X', 0.01, 'JPY', 'CAD', 'カナダドル/円', 2.0, 25, 'forex', 3),
    ('CHF/JPY', 'CHFJPY=X', 0.01, 'JPY', 'CHF', 'スイスフラン/円', 2.0, 25, 'forex', 3),
    ('EUR/GBP', 'EURGBP=X', 0.0001, 'GBP', 'EUR', 'ユーロ/ポンド', 1.8, 15, 'forex', 5),
    ('EUR/AUD', 'EURAUD=X', 0.0001, 'AUD', 'EUR', 'ユーロ/豪ドル', 2.0, 20, 'forex', 5),
    ('EUR/CAD', 'EURCAD=X', 0.0001, 'CAD', 'EUR', 'ユーロ/カナダドル', 2.0, 20, 'forex', 5),
    ('AUD/CAD', 'AUDCAD=X', 0.0001, 'CAD', 'AUD', '豪ドル/カナダドル', 1.8, 15, 'forex', 5),
    ('AUD/NZD', 'AUDNZD=X', 0.0001, 'NZD', 'AUD', '豪ドル/NZドル', 1.5, 15, 'forex', 5),
    ('GBP/JPY', 'GBPJPY=X', 0.01, 'JPY', 'GBP', 'ポンド/円', 2.2, 30, 'forex', 3),
]

results = []
for sym, ticker, pip_val, quote, base, name, sl_m, min_p, atype, dec in candidate_definitions:
    SUPPORTED_PAIRS[sym] = {
        'ticker': ticker, 'pip_value': pip_val, 'quote_currency': quote, 'base_currency': base,
        'name': name, 'sl_multiplier': sl_m, 'min_pips': min_p, 'adx_threshold': 20.0,
        'asset_type': atype, 'decimals': dec, 'leverage': 25.0, 'unit_name': '通貨'
    }
    for adx in [18.0, 20.0, 22.0, 24.0]:
        try:
            res = run_backtest(sym, timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=700, adx_threshold=adx)
            results.append({
                'sym': sym, 'name': name, 'adx': adx,
                'trades': res['total_trades'], 'wins': res['win_count'], 'losses': res['loss_count'],
                'win_rate': res['win_rate'], 'pnl': res['net_pnl'], 'pf': res['profit_factor']
            })
        except Exception as e:
            pass

# Filter profitable candidates with win_rate >= 55%
print("=== 高勝率 (55%以上) かつ 黒字の候補ペア ===")
filtered = [r for r in results if r['win_rate'] >= 55.0 and r['pnl'] > 2000 and r['trades'] >= 5]
filtered.sort(key=lambda x: (x['win_rate'], x['pnl']), reverse=True)
for r in filtered:
    print(f"{r['sym']:14} | {r['name']:15} | ADX: {r['adx']:4.1f} | {r['trades']:2d}戦 {r['wins']:2d}勝{r['losses']:2d}敗 (勝率 {r['win_rate']:4.1f}%) | 損益: {r['pnl']:+8.1f}円 | PF: {r['pf']:4.2f}")

if not filtered:
    print("55%以上の該当なし。50%以上を表示:")
    filtered50 = [r for r in results if r['win_rate'] >= 50.0 and r['pnl'] > 0]
    filtered50.sort(key=lambda x: (x['win_rate'], x['pnl']), reverse=True)
    for r in filtered50:
        print(f"{r['sym']:14} | {r['name']:15} | ADX: {r['adx']:4.1f} | {r['trades']:2d}戦 {r['wins']:2d}勝{r['losses']:2d}敗 (勝率 {r['win_rate']:4.1f}%) | 損益: {r['pnl']:+8.1f}円 | PF: {r['pf']:4.2f}")
