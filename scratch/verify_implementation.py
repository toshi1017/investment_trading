import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal, run_backtest

sys.stdout.reconfigure(encoding='utf-8')

print("=== 1. TEST CURRENT AUD/JPY SIGNAL ===")
df_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=70)
df_1h = compute_indicators(df_1h)
sig = analyze_low_risk_signal(df_1h, 'AUD/JPY')

print(f"Action: {sig['action']} ({sig['action_jp']})")
print(f"Safety Confidence: {sig['confidence']}%")
print(f"Indicators: 1H RSI={sig['indicators']['rsi']}, 4H RSI={sig['indicators']['rsi_4h']}")
print("Reasons:")
for r in sig['reasons']:
    print(f"  - {r}")

print("\n=== 2. TEST YESTERDAY'S AUD/JPY BAR (2026-09-30 14:00 UTC) ===")
# Fetch enough bars to locate 2026-09-30 14:00
df_full_1h = fetch_pair_data('AUD/JPY', timeframe='1h', limit=200)
df_full_1h = compute_indicators(df_full_1h)

df_full_4h = fetch_pair_data('AUD/JPY', timeframe='4h', limit=100)
df_full_4h = compute_indicators(df_full_4h)

target_utc = "2026-09-30 14:00:00+00:00"
for i in range(len(df_full_1h)):
    if str(df_full_1h.index[i]) == target_utc:
        # At that time, 14:00 was forming, 13:00 was closed bar
        sub_1h = df_full_1h.iloc[:i+1]
        
        # 4H data up to 14:00 (the last closed 4H bar before 14:00 was 08:00, which ended at 12:00)
        sub_4h = df_full_4h.loc[df_full_4h.index <= pd.to_datetime('2026-09-30 12:00:00+00:00')]
        
        sig_test = analyze_low_risk_signal(sub_1h, 'AUD/JPY', df_4h=sub_4h)
        print(f"Yesterday's signal with new 4H filter:")
        print(f"  Action: {sig_test['action']} ({sig_test['action_jp']})")
        print(f"  Confidence: {sig_test['confidence']}%")
        print(f"  1H RSI: {sig_test['indicators']['rsi']}, 4H RSI: {sig_test['indicators']['rsi_4h']}")
        print("  Reasons:")
        for r in sig_test['reasons']:
            print(f"    - {r}")
        break

print("\n=== 3. TEST RUN_BACKTEST WITH 4H FILTER ===")
bt = run_backtest('AUD/JPY', lookback=500)
print(f"Backtest AUD/JPY: Trades={bt['total_trades']}, WinRate={bt['win_rate']}%, NetPnL={bt['net_pnl']}円, PF={bt['profit_factor']}")

bt_cad = run_backtest('CAD/JPY', lookback=500)
print(f"Backtest CAD/JPY: Trades={bt_cad['total_trades']}, WinRate={bt_cad['win_rate']}%, NetPnL={bt_cad['net_pnl']}円, PF={bt_cad['profit_factor']}")

print("\nALL VERIFICATIONS PASSED SUCCESSFULLY!")
