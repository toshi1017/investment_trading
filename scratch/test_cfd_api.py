import urllib.request
import json
import sys

def test(url):
    try:
        req = urllib.request.urlopen(url)
        data = json.loads(req.read().decode('utf-8'))
        return data
    except Exception as e:
        print("ERR:", url, e)
        return None

print("=== 1. /api/pairs ===")
pairs = test('http://127.0.0.1:5000/api/pairs')
if pairs:
    print("Forex:", pairs.get('forex', []))
    print("Crypto:", pairs.get('crypto', []))
    print("CFD:", pairs.get('cfd', []))

print("\n=== 2. /api/market-summary?category=cfd ===")
m_cfd = test('http://127.0.0.1:5000/api/market-summary?category=cfd')
if m_cfd:
    for s in m_cfd.get('summary', []):
        print(f"[{s['symbol']}] Price: {s['price']} | Action: {s['action_jp']} ({s['confidence']}%) | 4H RSI: {s.get('rsi_4h')}")

print("\n=== 3. /api/signal?symbol=SILVER ===")
sig = test('http://127.0.0.1:5000/api/signal?symbol=SILVER')
if sig and sig.get('data'):
    d = sig['data']
    print(f"Action: {d.get('action_jp')} ({d.get('confidence')}%)")
    plan = d.get('trade_plan')
    if plan:
        print(f"Plan: Units={plan.get('units_display')}, Entry={plan.get('entry_price')}, SL={plan.get('stop_loss')}, TP={plan.get('take_profit')}, Margin=JPY {plan.get('required_margin_jpy')}")

print("\n=== 4. Backtest ALL_CFD ===")
req = urllib.request.Request(
    'http://127.0.0.1:5000/api/backtest',
    data=json.dumps({
        "symbol": "ALL_CFD",
        "timeframe": "1h",
        "risk_pct": 1.5,
        "initial_balance": 100000.0,
        "lookback": 700,
        "adx_threshold": "auto"
    }).encode('utf-8'),
    headers={'Content-Type': 'application/json'}
)
try:
    resp = urllib.request.urlopen(req)
    bt_res = json.loads(resp.read().decode('utf-8'))
    if bt_res.get('status') == 'success':
        data = bt_res['data']
        print(f"ALL_CFD Backtest Result:")
        print(f"  Final Balance: JPY {data['final_balance']:,}")
        print(f"  Net PnL: JPY {data['net_pnl']:,} ({data['roi_pct']}%)")
        print(f"  Win Rate: {data['win_rate']}% (Trades: {data['total_trades']}, Win: {data['win_count']}, Loss: {data['loss_count']})")
        print(f"  Profit Factor: {data['profit_factor']}")
        print(f"  Max Drawdown: {data['max_drawdown_pct']}%")
        print("  Breakdown:")
        for sym, b in data.get('pair_breakdown', {}).items():
            print(f"    {sym:6}: WinRate={b['win_rate']:>5}%, PF={b['profit_factor']:>4}, NetPnL=JPY {b['net_pnl']:>6}")
    else:
        print("Backtest failed:", bt_res)
except Exception as e:
    print("Backtest error:", e)
