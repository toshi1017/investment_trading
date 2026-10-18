import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

for lookback in [2200, 4400]:
    print(f"\n=================== LOOKBACK: {lookback} ===================")
    target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']
    tot_pnl = 0.0
    tot_trades = 0
    tot_wins = 0
    tot_losses = 0
    tot_win_pnl = 0.0
    tot_loss_pnl = 0.0

    for sym in target_syms:
        res = run_backtest(sym, timeframe='1h', initial_balance=100000.0, risk_pct=1.5, lookback=lookback)
        w_pnl = sum(t['pnl_jpy'] for t in res['trades'] if t['pnl_jpy'] > 0)
        l_pnl = abs(sum(t['pnl_jpy'] for t in res['trades'] if t['pnl_jpy'] < 0))
        calc_net = w_pnl - l_pnl
        print(f"{sym:8} | Net: {res['net_pnl']:+9.1f} | CalcNet: {calc_net:+9.1f} | WinPnl: {w_pnl:8.1f} | LossPnl: {l_pnl:8.1f} | Trades: {res['total_trades']:2d} ({res['win_count']}W {res['loss_count']}L, {res['win_rate']}%) | PF: {res['profit_factor']}")
        tot_pnl += res['net_pnl']
        tot_trades += res['total_trades']
        tot_wins += res['win_count']
        tot_losses += res['loss_count']
        tot_win_pnl += w_pnl
        tot_loss_pnl += l_pnl

    print("-" * 75)
    overall_wr = round(tot_wins / tot_trades * 100, 1) if tot_trades > 0 else 0
    overall_pf = round(tot_win_pnl / tot_loss_pnl, 2) if tot_loss_pnl > 0 else 999
    print(f"TOTAL: {tot_trades} trades, {tot_wins}W {tot_losses}L ({overall_wr}%) | Total Net: {tot_pnl:+9.1f} | WinPnl: {tot_win_pnl:.1f} | LossPnl: {tot_loss_pnl:.1f} | PF: {overall_pf}")
