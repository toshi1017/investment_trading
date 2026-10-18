import sys, os
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
sys.path.append(os.path.abspath('.'))

from trading_engine import SUPPORTED_PAIRS, fetch_pair_data, compute_indicators, analyze_low_risk_signal, run_backtest

print("=== Current SUPPORTED_PAIRS ===")
fx_pairs = [k for k, v in SUPPORTED_PAIRS.items() if v.get('asset_type') == 'forex']
print("FX Pairs count:", len(fx_pairs), "->", fx_pairs)

for sym in fx_pairs:
    df = fetch_pair_data(sym, timeframe='1h', limit=70)
    df = compute_indicators(df)
    sig = analyze_low_risk_signal(df, sym)
    bt = run_backtest(sym, timeframe='1h', lookback=400)
    print(f"[{sym}] Signal: {sig['action']} ({sig['action_jp']}) | Backtest WinRate: {bt['win_rate']}%, PnL: ¥{bt['net_pnl']:,}")

print("\nVerification successful!")
