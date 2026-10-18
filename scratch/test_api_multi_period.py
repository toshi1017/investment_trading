import urllib.request
import json

for lb in [700, 2200, 4400]:
    req = urllib.request.Request(
        'http://127.0.0.1:5000/api/backtest',
        data=json.dumps({'symbol': 'ALL_FOREX', 'timeframe': '1h', 'lookback': lb, 'adx_threshold': 'AUTO'}).encode('utf-8'),
        headers={'Content-Type': 'application/json'}
    )
    res = urllib.request.urlopen(req)
    resp = json.loads(res.read().decode('utf-8'))
    data = resp['data']
    print(f"=== Lookback {lb} ({data['symbol']}) ===")
    print(f"Final Balance: JPY {data['final_balance']:,.1f} | Net PnL: JPY {data['net_pnl']:+,.1f} (ROI: {data['roi_pct']}%)")
    print(f"Trades: {data['total_trades']} ({data['win_count']}W {data['loss_count']}L, WinRate: {data['win_rate']}%) | PF: {data['profit_factor']} | MaxDD: {data['max_drawdown_pct']}%")
    print("Breakdown:")
    for sym, b in data.get('pair_breakdown', {}).items():
        print(f"  {sym:8}: {b['total_trades']:2d}t ({b['win_count']}W {b['loss_count']}L, {b['win_rate']:4.1f}%) | Net: {b['net_pnl']:+9.1f} JPY | PF: {b['profit_factor']}")
    print()
