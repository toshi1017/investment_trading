import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from trading_engine import run_backtest, SUPPORTED_PAIRS

# Test optimized settings for long-term consistency
test_params = {
    'EUR/USD': {'sl_mult': 1.8, 'min_pips': 15, 'adx': 22.0},
    'USD/JPY': {'sl_mult': 1.8, 'min_pips': 20, 'adx': 25.0},
    'USD/CAD': {'sl_mult': 2.0, 'min_pips': 15, 'adx': 24.0},
    'NZD/USD': {'sl_mult': 2.0, 'min_pips': 18, 'adx': 24.0},
    'AUD/JPY': {'sl_mult': 2.0, 'min_pips': 25, 'adx': 20.0},
}

for sym, p in test_params.items():
    SUPPORTED_PAIRS[sym]['sl_multiplier'] = p['sl_mult']
    SUPPORTED_PAIRS[sym]['min_pips'] = p['min_pips']
    SUPPORTED_PAIRS[sym]['adx_threshold'] = p['adx']

for lb, title in [(700, "2ヶ月"), (2200, "6ヶ月"), (4400, "12ヶ月")]:
    print(f"\n=================== {title} ({lb}本) ===================")
    tot_pnl = 0.0
    tot_w = 0
    tot_l = 0
    tot_profit = 0.0
    tot_loss = 0.0
    for sym in test_params.keys():
        r = run_backtest(sym, '1h', 100000.0, 1.5, lb)
        print(f"{sym:8} | {r['total_trades']:2d}t ({r['win_count']}W {r['loss_count']}L, {r['win_rate']:4.1f}%) | 損益: {r['net_pnl']:+9.1f}円 | PF: {r['profit_factor']:4.2f} | DD: {r['max_drawdown_pct']}%")
        tot_pnl += r['net_pnl']
        tot_w += r['win_count']
        tot_l += r['loss_count']
        tot_profit += r['total_profit']
        tot_loss += r['total_loss']
    tot_trades = tot_w + tot_l
    wr = round(tot_w / tot_trades * 100, 1) if tot_trades > 0 else 0
    pf = round(tot_profit / tot_loss, 2) if tot_loss > 0 else 0
    print("-" * 75)
    print(f">> 合計: {tot_trades}戦 {tot_w}勝 {tot_l}敗 (勝率 {wr}%) | 純損益: {tot_pnl:+9.1f}円 | PF: {pf}")
