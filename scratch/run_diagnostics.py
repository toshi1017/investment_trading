import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

pairs = ['EUR/USD', 'USD/JPY', 'USD/CAD', 'NZD/USD', 'AUD/JPY']

for lb, title in [(700, "2ヶ月"), (2200, "6ヶ月"), (4400, "12ヶ月")]:
    print(f"\n=================== {title} ({lb}本) ===================")
    tot_pnl = 0.0
    tot_w = 0
    tot_l = 0
    tot_profit = 0.0
    tot_loss = 0.0
    for sym in pairs:
        r = run_backtest(sym, '1h', 100000.0, 1.5, lb)
        print(f"{sym:8} | {r['total_trades']:2d}戦 {r['win_count']:2d}勝 {r['loss_count']:2d}敗 ({r['win_rate']:4.1f}%) | 損益: {r['net_pnl']:+9.1f}円 | 利益: {r['total_profit']:8.1f} | 損失: {r['total_loss']:8.1f} | PF: {r['profit_factor']:4.2f} | DD: {r['max_drawdown_pct']}%")
        tot_pnl += r['net_pnl']
        tot_w += r['win_count']
        tot_l += r['loss_count']
        tot_profit += r['total_profit']
        tot_loss += r['total_loss']
    tot_trades = tot_w + tot_l
    wr = round(tot_w / tot_trades * 100, 1) if tot_trades > 0 else 0
    pf = round(tot_profit / tot_loss, 2) if tot_loss > 0 else 0
    print("-" * 80)
    print(f">> 合計: {tot_trades}戦 {tot_w}勝 {tot_l}敗 (勝率 {wr}%) | 純損益: {tot_pnl:+9.1f}円 | 総利益: {tot_profit:.1f} | 総損失: {tot_loss:.1f} | PF: {pf}")
