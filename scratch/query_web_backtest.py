import urllib.request
import json
import sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

symbols = ['SILVER', 'COPPER', 'US500', 'GOLD', 'US100']
lookbacks = [
    (700, "2ヶ月 (700本)"),
    (2200, "6ヶ月 (2200本)"),
    (4400, "12ヶ月 (4400本)"),
    (8800, "24ヶ月 (8800本)")
]

def query_backtest(sym, lb):
    url = 'http://127.0.0.1:5000/api/backtest'
    payload = {
        "symbol": sym,
        "timeframe": "1h",
        "risk_pct": 1.5,
        "initial_balance": 100000.0,
        "lookback": lb,
        "adx_threshold": "auto"
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json'}
    )
    try:
        resp = urllib.request.urlopen(req, timeout=60)
        data = json.loads(resp.read().decode('utf-8'))
        if data.get('status') == 'success':
            return data['data']
        else:
            return {'error': data.get('message')}
    except Exception as e:
        return {'error': str(e)}

print(f"{'期間':<14} | {'銘柄':<7} | {'損益(円)':<10} | {'勝率':<8} | {'PF':<6} | {'取引数':<7} | {'勝/負':<7} | {'MaxDD':<7}")
print("=" * 78)

for lb, label in lookbacks:
    for sym in symbols:
        res = query_backtest(sym, lb)
        if 'error' in res:
            print(f"{label:<14} | {sym:<7} | ERROR: {res['error']}")
        else:
            sign = '+' if res['net_pnl'] >= 0 else ''
            print(f"{label:<14} | {sym:<7} | {sign}{res['net_pnl']:>8.0f}円 | {res['win_rate']:>6.1f}% | {res['profit_factor']:>5.2f} | {res['total_trades']:>5}回 | {res['win_count']}/{res['loss_count']:<5} | {res['max_drawdown_pct']:>5.1f}%")
    print("-" * 78)

# Also test ALL_CFD
print("\n=== Testing ALL_CFD Portfolio across periods ===")
for lb, label in lookbacks:
    res = query_backtest('ALL_CFD', lb)
    if 'error' not in res:
        sign = '+' if res['net_pnl'] >= 0 else ''
        print(f"{label:<14} | 合計損益: {sign}{res['net_pnl']:>8.0f}円 | 勝率: {res['win_rate']:>5.1f}% | PF: {res['profit_factor']:>4.2f} | 取引数: {res['total_trades']:>3}回 ({res['win_count']}/{res['loss_count']}) | MaxDD: {res['max_drawdown_pct']:>4.1f}%")
