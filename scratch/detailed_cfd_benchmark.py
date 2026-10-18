import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import pandas as pd
import numpy as np
import yfinance as yf
import ta

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

from fast_cfd_backtest import tickers_to_test, compute_indicators, fast_backtest

# Evaluate each instrument on 365 days (approx 1 year)
print("=== DETAILED CFD BENCHMARK & SELECTION (1-Year / 365 Days) ===", flush=True)

rankings = []

for sym, info in tickers_to_test.items():
    t = yf.Ticker(info['ticker'])
    df_raw = t.history(period='365d', interval='1h')
    if len(df_raw) < 100:
        continue

    df_1h = compute_indicators(df_raw)
    df_4h_raw = df_raw.resample('4h').agg({
        'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
    }).dropna()
    df_4h = compute_indicators(df_4h_raw)

    df_4h_closed = df_4h[['rsi']].copy()
    df_4h_closed['closed_at'] = df_4h.index + pd.Timedelta(hours=4)
    df_4h_closed['closed_at'] = df_4h_closed['closed_at'].astype(df_1h.index.dtype)
    df_4h_closed = df_4h_closed.rename(columns={'rsi': 'rsi_4h'}).sort_values('closed_at')

    df_1h_sorted = df_1h.sort_index()
    merged = pd.merge_asof(df_1h_sorted, df_4h_closed, left_index=True, right_on='closed_at', direction='backward')
    merged.index = df_1h_sorted.index
    df = merged

    pip_val = info['pip_value']
    pip_conv = 1.0 if info['quote'] == 'JPY' else 150.0

    all_runs = []
    for sl_m in [1.5, 1.8, 2.0, 2.5]:
        for adx_t in [18.0, 20.0, 22.0, 25.0]:
            for min_p in [10, 20, 30, 50]:
                for rr in [1.5, 1.8]:
                    res = fast_backtest(df, pip_val, pip_conv, sl_m, min_p, adx_t, rr)
                    if res['trades'] >= 3:
                        all_runs.append({
                            **res,
                            'symbol': sym,
                            'name': info['name'],
                            'quote': info['quote'],
                            'type': info['type'],
                            'sl_multiplier': sl_m,
                            'min_pips': min_p,
                            'adx_threshold': adx_t,
                            'risk_reward': rr
                        })

    if all_runs:
        all_runs.sort(key=lambda x: (x['win_rate'], x['pf'], x['net_pnl']), reverse=True)
        best = all_runs[0]
        rankings.append(best)
        print(f"[{sym} - {info['name']}]: Top WinRate={best['win_rate']}%, PF={best['pf']}, Trades={best['trades']}, NetPnL={best['net_pnl']:+,.0f}円 (SL:{best['sl_multiplier']}x, ADX:{best['adx_threshold']}, RR:1:{best['risk_reward']})", flush=True)

rankings.sort(key=lambda x: (x['win_rate'] >= 60.0, x['pf'], x['net_pnl']), reverse=True)

print("\n" + "="*95, flush=True)
print(f"{'Rank':<4} | {'Symbol':<8} | {'Name':<22} | {'Trades':<6} | {'WinRate':<8} | {'Net PnL':<12} | {'PF':<6} | {'Best Settings'}", flush=True)
print("="*95, flush=True)
for idx, r in enumerate(rankings, 1):
    setting_str = f"SL:{r['sl_multiplier']}x, ADX:{r['adx_threshold']}, RR:1:{r['risk_reward']}"
    print(f"#{idx:<3} | {r['symbol']:<8} | {r['name']:<22} | {r['trades']:<6} | {r['win_rate']:<7.1f}% | {r['net_pnl']:+10,.0f}円 | {r['pf']:<6.2f} | {setting_str}", flush=True)
print("="*95, flush=True)
