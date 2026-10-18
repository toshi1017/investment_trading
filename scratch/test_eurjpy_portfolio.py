import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import yfinance as yf
import ta

test_pairs = {
    'EUR/USD': {'ticker': 'EURUSD=X', 'pip_val': 0.0001, 'pip_conv': 150.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 15},
    'USD/JPY': {'ticker': 'USDJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 25.0, 'sl_m': 1.8, 'min_pips': 20},
    'USD/CAD': {'ticker': 'USDCAD=X', 'pip_val': 0.0001, 'pip_conv': 110.0, 'adx': 24.0, 'sl_m': 2.0, 'min_pips': 15},
    'AUD/JPY': {'ticker': 'AUDJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 20.0, 'sl_m': 2.0, 'min_pips': 25},
    'EUR/JPY': {'ticker': 'EURJPY=X', 'pip_val': 0.01, 'pip_conv': 1.0, 'adx': 22.0, 'sl_m': 1.8, 'min_pips': 20},
}

dfs = {}
for sym, info in test_pairs.items():
    df = yf.download(info['ticker'], period='730d', interval='1h', progress=False, auto_adjust=True)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()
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
    dfs[sym] = df

for lb, name in [(700, "2ヶ月 (700本)"), (2200, "6ヶ月 (2,200本)"), (4400, "12ヶ月 (4,400本)")]:
    print(f"\n==================== {name} ====================")
    tot_t, tot_w, tot_pnl = 0, 0, 0.0
    tot_pos, tot_neg = 0.0, 0.0
    for sym, info in test_pairs.items():
        sub = dfs[sym].iloc[-min(lb, len(dfs[sym])):]
        active = None
        trades = []
        balance = 100000.0
        pip_val = info['pip_val']
        pip_conv = info['pip_conv']
        sl_m = info['sl_m']
        min_pips = info['min_pips']
        target_adx = info['adx']
        
        for i in range(50, len(sub)):
            bar, prev = sub.iloc[i], sub.iloc[i-1]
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
        wr = (w / t * 100) if t > 0 else 0
        pos = sum(x for x in trades if x > 0)
        neg = abs(sum(x for x in trades if x < 0))
        pf = round(pos / neg, 2) if neg > 0 else 999.0
        print(f"  {sym:8s}: {t:2d}戦 {w:2d}勝 {t-w:2d}敗 (勝率: {wr:4.1f}%) | 損益: {pnl:+8.1f}円 | PF: {pf}")
        tot_t += t
        tot_w += w
        tot_pnl += pnl
        tot_pos += pos
        tot_neg += neg
        
    overall_wr = (tot_w / tot_t * 100) if tot_t > 0 else 0
    overall_pf = round(tot_pos / tot_neg, 2) if tot_neg > 0 else 999.0
    print(f" >> 【ポートフォリオ全体】 {tot_t}戦 {tot_w}勝 {tot_t-tot_w}敗 (勝率: {overall_wr:4.1f}%) | 純損益: {tot_pnl:+,.1f}円 | PF: {overall_pf}")
