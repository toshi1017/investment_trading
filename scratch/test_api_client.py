import urllib.request
import json

import sys
sys.stdout.reconfigure(encoding='utf-8')

for lb, name in [(700, '2ヶ月 (700本)'), (2200, '6ヶ月 (2,200本)'), (4400, '12ヶ月 (4,400本)')]:
    req = urllib.request.Request(
        'http://127.0.0.1:5000/api/backtest',
        data=json.dumps({
            'symbol': 'ALL_FOREX',
            'timeframe': '1h',
            'lookback': lb,
            'risk_pct': 1.5,
            'adx_threshold': 'AUTO'
        }).encode('utf-8'),
        headers={'Content-Type': 'application/json'}
    )
    res = urllib.request.urlopen(req)
    d = json.loads(res.read().decode('utf-8'))['data']
    print(f"=== {name} ===")
    print(f"最終資産: JPY {d['final_balance']:,.1f} | 純損益: JPY {d['net_pnl']:+,.1f} ({d['roi_pct']:+.2f}%)")
    print(f"総トレード: {d['total_trades']}回 (勝: {d['win_count']} / 負: {d['loss_count']}, 勝率: {d['win_rate']}%) | PF: {d['profit_factor']} | 最大DD: {d['max_drawdown_pct']}%")
    for sym, p in d['pair_breakdown'].items():
        print(f"  {sym:8s}: {p['total_trades']}戦 {p['win_count']}勝{p['loss_count']}敗 ({p['win_rate']}%) | 損益: {p['net_pnl']:+,.1f}円 | PF: {p['profit_factor']}")
    print()

