import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import yfinance as yf
import ta

candidate_pairs = [
    # JPY cross
    {'name': 'USD/JPY', 'ticker': 'USDJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 25.0, 'sl_m': 1.8, 'min_pips': 20},
    {'name': 'EUR/JPY', 'ticker': 'EURJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 20},
    {'name': 'AUD/JPY', 'ticker': 'AUDJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 20.0, 'sl_m': 2.0, 'min_pips': 25},
    {'name': 'GBP/JPY', 'ticker': 'GBPJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 2.0, 'min_pips': 25},
    {'name': 'CAD/JPY', 'ticker': 'CADJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 20},
    {'name': 'CHF/JPY', 'ticker': 'CHFJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 20},
    {'name': 'NZD/JPY', 'ticker': 'NZDJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 20},
    # USD pairs
    {'name': 'EUR/USD', 'ticker': 'EURUSD=X', 'pip_val': 0.0001, 'pip_conv': 150.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 15},
    {'name': 'USD/CAD', 'ticker': 'USDCAD=X', 'pip_val': 0.0001, 'pip_conv': 110.0, 'adx': 24.0, 'sl_m': 2.0, 'min_pips': 15},
    {'name': 'AUD/USD', 'ticker': 'AUDUSD=X', 'pip_val': 0.0001, 'pip_conv': 150.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 15},
    {'name': 'GBP/USD', 'ticker': 'GBPUSD=X', 'pip_val': 0.0001, 'pip_conv': 150.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 15},
    {'name': 'NZD/USD', 'ticker': 'NZDUSD=X', 'pip_val': 0.0001, 'pip_conv': 150.0, 'adx': 24.0, 'sl_m': 2.0, 'min_pips': 18},
    # European crosses
    {'name': 'EUR/GBP', 'ticker': 'EURGBP=X', 'pip_val': 0.0001, 'pip_conv': 190.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 15},
    {'name': 'EUR/AUD', 'ticker': 'EURAUD=X', 'pip_val': 0.0001, 'pip_conv': 100.0, 'adx': 22.0, 'sl_m': 2.0, 'min_pips': 20},
]

print("Fetching and analyzing data for all candidate currency pairs...")

def test_pair_period(df, info, lb):
    sub = df.iloc[-min(lb, len(df)):]
    active = None
    trades = []
    balance = 100000.0
    pip_val = info['pip_val']
    pip_conv = info['pip_conv']
    sl_m = info['sl_m']
    min_pips = info['min_pips']
    target_adx = info['adx']
    
    for i in range(50, len(sub)):
        bar = sub.iloc[i]
        prev = sub.iloc[i-1]
        h, l, p = float(bar['High']), float(bar['Low']), float(bar['Close'])
        
        if active is not None:
            closed, exit_p = False, None
            if active['type'] == 'BUY':
                if l <= active['sl']: closed, exit_p = True, active['sl']
                elif h >= active['tp']: closed, exit_p = True, active['tp']
            else:
                if h >= active['sl']: closed, exit_p = True, active['sl']
                elif l <= active['tp']: closed, exit_p = True, active['tp']
            if closed:
                diff = (exit_p - active['p']) if active['type'] == 'BUY' else (active['p'] - exit_p)
                pnl = diff * active['u'] * pip_conv
                balance += pnl
                trades.append(pnl)
                active = None
                
        if active is None:
            if float(bar['adx']) >= target_adx:
                m, s = float(bar['macd_line']), float(bar['macd_signal'])
                pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
                cup = (pm <= ps) and (m > s)
                cdown = (pm >= ps) and (m < s)
                e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
                slope = float(bar['ema_50_slope'])
                rsi = float(bar['rsi'])
                sl_dist = max(float(bar['atr']) * sl_m, min_pips * pip_val)
                tp_dist = sl_dist * 1.5
                u = max(1000, int((balance * 0.015 / (sl_dist * pip_conv)) // 1000) * 1000)
                
                if cup and (p > e200 or p > e50) and slope >= -0.01 and (40 <= rsi <= 62):
                    active = {'type': 'BUY', 'p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'u': u}
                elif cdown and (p < e200 or p < e50) and slope <= 0.01 and (38 <= rsi <= 60):
                    active = {'type': 'SELL', 'p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'u': u}
                    
    t = len(trades)
    w = sum(1 for x in trades if x > 0)
    pnl = sum(trades)
    wr = round(w / t * 100, 1) if t > 0 else 0.0
    pos = sum(x for x in trades if x > 0)
    neg = abs(sum(x for x in trades if x < 0))
    pf = round(pos / neg, 2) if neg > 0 else 999.0
    return {'trades': t, 'wins': w, 'losses': t - w, 'win_rate': wr, 'pnl': round(pnl, 1), 'pf': pf}

results = []

for pair in candidate_pairs:
    try:
        df = yf.download(pair['ticker'], period='730d', interval='1h', progress=False, auto_adjust=True)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
        if len(df) < 500:
            continue
        df['ema_20'] = ta.trend.EMAIndicator(df['Close'], 20).ema_indicator()
        df['ema_50'] = ta.trend.EMAIndicator(df['Close'], 50).ema_indicator()
        df['ema_200'] = ta.trend.EMAIndicator(df['Close'], 200).ema_indicator()
        df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)
        macd = ta.trend.MACD(df['Close'], 26, 12, 9)
        df['macd_line'] = macd.macd()
        df['macd_signal'] = macd.macd_signal()
        df['rsi'] = ta.momentum.RSIIndicator(df['Close'], 14).rsi()
        df['atr'] = ta.volatility.AverageTrueRange(df['High'], df['Low'], df['Close'], 14).average_true_range()
        df['adx'] = ta.trend.ADXIndicator(df['High'], df['Low'], df['Close'], 14).adx()
        
        m2 = test_pair_period(df, pair, 700)
        m6 = test_pair_period(df, pair, 2200)
        m12 = test_pair_period(df, pair, 4400)
        
        results.append({
            'name': pair['name'],
            'ticker': pair['ticker'],
            'm2': m2,
            'm6': m6,
            'm12': m12,
            'avg_wr': round((m2['win_rate'] + m6['win_rate'] + m12['win_rate']) / 3, 1),
            'tot_pnl_12m': m12['pnl']
        })
    except Exception as e:
        print(f"Error fetching {pair['name']}: {e}")

# Sort by 12m Win Rate & 12m PnL
results.sort(key=lambda r: (r['m12']['win_rate'], r['m12']['pnl']), reverse=True)

print("\n" + "=" * 110)
print(f"{'銘柄':<8} | {'2ヶ月 (700本)':<25} | {'6ヶ月 (2,200本)':<25} | {'12ヶ月 (4,400本)':<28} | {'総合勝率':<6} | {'判定'}")
print("=" * 110)

for r in results:
    m2 = r['m2']
    m6 = r['m6']
    m12 = r['m12']
    s2 = f"{m2['trades']:2d}t {m2['win_rate']:4.1f}% ({m2['pnl']:+6.0f}円)"
    s6 = f"{m6['trades']:2d}t {m6['win_rate']:4.1f}% ({m6['pnl']:+6.0f}円)"
    s12 = f"{m12['trades']:2d}t {m12['win_rate']:4.1f}% ({m12['pnl']:+7.0f}円, PF{m12['pf']})"
    avg = r['avg_wr']
    
    # Rating
    if m12['win_rate'] >= 45.0 and m12['pnl'] > 0 and m6['pnl'] > 0:
        verdict = "⭐⭐⭐ 極めて優秀 (推奨)"
    elif m12['win_rate'] >= 40.0 and m12['pnl'] > 0:
        verdict = "⭐⭐ 優秀 (候補)"
    elif m12['pnl'] > 0:
        verdict = "⭐ 黒字維持"
    else:
        verdict = "❌ 不適格 (除外推奨)"
        
    print(f"{r['name']:<8} | {s2:<25} | {s6:<25} | {s12:<28} | {avg:5.1f}% | {verdict}")
print("=" * 110)
