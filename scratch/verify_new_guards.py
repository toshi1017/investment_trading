import sys, os
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
sys.path.append(os.getcwd())
from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal, run_backtest, SUPPORTED_PAIRS

print("=== 1. Checking All Supported Pairs ===")
for sym in ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY', 'BTC/USDT', 'GOLD']:
    df = fetch_pair_data(sym, timeframe='1h', limit=70)
    df = compute_indicators(df)
    sig = analyze_low_risk_signal(df, sym)
    print(f"[{sym}] Action: {sig['action']} ({sig['action_jp']}) | Conf: {sig['confidence']}% | Price: {sig['current_price']}")
    if sig['reasons']:
        print(f"  Reason: {sig['reasons'][0]}")

print("\n=== 2. Backtest verification (AUD/JPY, EUR/USD) ===")
for sym in ['AUD/JPY', 'EUR/USD']:
    bt = run_backtest(sym, timeframe='1h', lookback=300)
    print(f"[{sym}] Backtest: Trades: {bt['total_trades']}, WinRate: {bt['win_rate']}%, Final Balance: ¥{bt['final_balance']:,}, Max DD: {bt['max_drawdown_pct']}%")
