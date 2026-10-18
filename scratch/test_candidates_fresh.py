import sys
import os
sys.path.append(os.path.abspath('.'))
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import yfinance as yf
import ta

candidates = ['EURJPY=X', 'GBPJPY=X', 'USDCHF=X', 'EURGBP=X', 'NZDJPY=X']

for ticker in candidates:
    df = yf.download(ticker, period='365d', interval='1h', progress=False, auto_adjust=True)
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
    
    pip_val = 0.01 if 'JPY' in ticker else 0.0001
    pip_conv = 1.0 if 'JPY' in ticker else 150.0
    
    for lb, name in [(2200, "6ヶ月"), (4400, "12ヶ月")]:
        sub = df.iloc[-min(lb, len(df)):]
        active = None
        trades = []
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
                    trades.append(diff * active['u'] * pip_conv)
                    active = None
            if active is None:
                if float(bar['adx']) >= 22:
                    m, s = float(bar['macd_line']), float(bar['macd_signal'])
                    pm, ps = float(prev['macd_line']), float(prev['macd_signal'])
                    cup = (pm <= ps) and (m > s)
                    cdown = (pm >= ps) and (m < s)
                    e50, e200 = float(bar['ema_50']), float(bar['ema_200'])
                    slope = float(bar['ema_50_slope'])
                    rsi = float(bar['rsi'])
                    sl_dist = max(float(bar['atr']) * 1.8, 15 * pip_val)
                    tp_dist = sl_dist * 1.5
                    u = max(1000, int((1500 / (sl_dist * pip_conv)) // 1000) * 1000)
                    if cup and (p > e200 or p > e50) and slope >= -0.01 and (40 <= rsi <= 62):
                        active = {'type': 'BUY', 'p': p, 'sl': p - sl_dist, 'tp': p + tp_dist, 'u': u}
                    elif cdown and (p < e200 or p < e50) and slope <= 0.01 and (38 <= rsi <= 60):
                        active = {'type': 'SELL', 'p': p, 'sl': p + sl_dist, 'tp': p - tp_dist, 'u': u}
        w = sum(1 for x in trades if x > 0)
        tot = len(trades)
        wr = (w / tot * 100) if tot > 0 else 0
        pnl = sum(trades)
        print(f"{ticker:8s} {name}: {tot:2d}戦 {w:2d}勝 ({wr:4.1f}%) | 損益: {pnl:+7.1f}円")
