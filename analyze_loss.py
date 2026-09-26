from trading_engine import run_backtest, SUPPORTED_PAIRS

for lookback in [400, 700]:
    print(f"\n=================== LOOKBACK: {lookback} BARS ===================")
    total_pnl = 0.0
    for sym in SUPPORTED_PAIRS:
        bt = run_backtest(sym, '1h', 100000.0, 1.5, lookback)
        total_pnl += bt['net_pnl']
        print(f"{sym:8}: PnL = {bt['net_pnl']:+8.1f} JPY | Trades = {bt['total_trades']:2d} | WinRate = {bt['win_rate']:5.1f}% | PF = {bt['profit_factor']:4.2f}")
    print(f"--> 5銘柄トータル純損益: {total_pnl:+8.1f} JPY")
