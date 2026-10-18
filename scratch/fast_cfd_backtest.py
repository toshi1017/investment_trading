import sys
import os
import pandas as pd
import numpy as np
import yfinance as yf
import ta

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

tickers_to_test = {
    'GOLD': {'ticker': 'GC=F', 'name': '金 (Gold / XAU)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.1, 'leverage': 20.0, 'unit': 'oz'},
    'US500': {'ticker': 'ES=F', 'name': 'S&P 500 (US 500)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 0.25, 'leverage': 10.0, 'unit': '単位'},
    'US100': {'ticker': 'NQ=F', 'name': 'ナスダック100 (US Tech 100)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0, 'unit': '単位'},
    'US30': {'ticker': 'YM=F', 'name': 'NYダウ (Wall Street 30)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0, 'unit': '単位'},
    'JP225': {'ticker': 'NIY=F', 'name': '日経225 (Japan 225)', 'quote': 'JPY', 'type': 'cfd_index', 'pip_value': 5.0, 'leverage': 10.0, 'unit': '単位'},
    'OIL': {'ticker': 'CL=F', 'name': 'WTI原油 (Crude Oil)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0, 'unit': 'バレル'},
    'SILVER': {'ticker': 'SI=F', 'name': '銀 (Silver / XAG)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0, 'unit': 'oz'},
    'NATGAS': {'ticker': 'NG=F', 'name': '天然ガス (Natural Gas)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.001, 'leverage': 20.0, 'unit': 'mmBtu'}
}

def compute_indicators(df):
    df = df.copy()
    c = df['Close']
    df['ema_20'] = ta.trend.EMAIndicator(c, window=20).ema_indicator()
    df['ema_50'] = ta.trend.EMAIndicator(c, window=50).ema_indicator()
    df['ema_200'] = ta.trend.EMAIndicator(c, window=200).ema_indicator()
    df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)
    macd_ind = ta.trend.MACD(c, window_slow=26, window_fast=12, window_sign=9)
    df['macd_line'] = macd_ind.macd()
    df['macd_signal'] = macd_ind.macd_signal()
    df['macd_hist'] = macd_ind.macd_diff()
    df['rsi'] = ta.momentum.RSIIndicator(c, window=14).rsi()
    df['atr'] = ta.volatility.AverageTrueRange(df['High'], df['Low'], c, window=14).average_true_range()
    df['adx'] = ta.trend.ADXIndicator(df['High'], df['Low'], c, window=14).adx()
    return df

def fast_backtest(df, pip_val, pip_conv, sl_m, min_p, adx_t, rr):
    # Extract numpy arrays for ultra-fast simulation
    closes = df['Close'].to_numpy()
    highs = df['High'].to_numpy()
    lows = df['Low'].to_numpy()
    ema_20s = df['ema_20'].to_numpy()
    ema_50s = df['ema_50'].to_numpy()
    ema_200s = df['ema_200'].to_numpy()
    ema_slopes = df['ema_50_slope'].to_numpy()
    macds = df['macd_line'].to_numpy()
    macd_sigs = df['macd_signal'].to_numpy()
    rsis = df['rsi'].to_numpy()
    atrs = df['atr'].to_numpy()
    adxs = df['adx'].to_numpy()
    rsi_4hs = df['rsi_4h'].to_numpy()

    balance = 100000.0
    wins = 0
    losses = 0
    tot_prof = 0.0
    tot_loss = 0.0
    trades_count = 0

    active_type = 0  # 1 for BUY, -1 for SELL, 0 for none
    sl = 0.0
    tp = 0.0
    units = 0.0
    entry_p = 0.0

    n = len(closes)
    for i in range(60, n):
        c_price = closes[i]
        high = highs[i]
        low = lows[i]

        # Check exit
        if active_type != 0:
            closed = False
            exit_price = 0.0
            if active_type == 1:
                if low <= sl:
                    closed = True
                    exit_price = sl
                elif high >= tp:
                    closed = True
                    exit_price = tp
            else:
                if high >= sl:
                    closed = True
                    exit_price = sl
                elif low <= tp:
                    closed = True
                    exit_price = tp

            if closed:
                diff = (exit_price - entry_p) if active_type == 1 else (entry_p - exit_price)
                pnl = diff * units * pip_conv
                balance += pnl
                trades_count += 1
                if pnl > 0:
                    wins += 1
                    tot_prof += pnl
                else:
                    losses += 1
                    tot_loss += abs(pnl)
                active_type = 0

        # Check entry
        if active_type == 0:
            if adxs[i] >= adx_t:
                prev_macd = macds[i - 1]
                prev_sig = macd_sigs[i - 1]
                macd = macds[i]
                macd_sig = macd_sigs[i]
                gc = (prev_macd <= prev_sig) and (macd > macd_sig)
                dc = (prev_macd >= prev_sig) and (macd < macd_sig)

                ema20 = ema_20s[i]
                ema50 = ema_50s[i]
                ema200 = ema_200s[i]
                slope = ema_slopes[i]
                rsi = rsis[i]
                rsi4h = rsi_4hs[i]

                is_bull = (c_price > ema200 or c_price > ema50) and (slope >= -0.01) and (ema20 >= ema50)
                is_bear = (c_price < ema200 or c_price < ema50) and (slope <= 0.01) and (ema20 <= ema50)

                atr = atrs[i] if not np.isnan(atrs[i]) else (c_price * 0.005)

                if is_bull and gc and (40.0 <= rsi <= 62.0) and (rsi4h < 70.0):
                    sl_dist = max(atr * sl_m, min_p * pip_val)
                    tp_dist = sl_dist * rr
                    sl = c_price - sl_dist
                    tp = c_price + tp_dist
                    max_l = balance * 0.015
                    l_per_u = sl_dist * pip_conv
                    units = max(0.1, round(max_l / l_per_u, 3)) if l_per_u > 0 else 1.0
                    entry_p = c_price
                    active_type = 1

                elif is_bear and dc and (38.0 <= rsi <= 60.0) and (rsi4h > 30.0):
                    sl_dist = max(atr * sl_m, min_p * pip_val)
                    tp_dist = sl_dist * rr
                    sl = c_price + sl_dist
                    tp = c_price - tp_dist
                    max_l = balance * 0.015
                    l_per_u = sl_dist * pip_conv
                    units = max(0.1, round(max_l / l_per_u, 3)) if l_per_u > 0 else 1.0
                    entry_p = c_price
                    active_type = -1

    win_rate = (wins / trades_count * 100) if trades_count > 0 else 0.0
    pf = (tot_prof / tot_loss) if tot_loss > 0 else (999.0 if tot_prof > 0 else 0.0)
    net_pnl = balance - 100000.0

    return {
        'trades': trades_count,
        'wins': wins,
        'losses': losses,
        'win_rate': round(win_rate, 1),
        'net_pnl': round(net_pnl, 1),
        'pf': round(pf, 2)
    }

if __name__ == '__main__':
    results = []

    for sym, info in tickers_to_test.items():
        print(f"Fetching data for {sym} ({info['name']})...", flush=True)
        t = yf.Ticker(info['ticker'])
        df_raw = t.history(period='730d', interval='1h')
        if len(df_raw) < 200:
            df_raw = t.history(period='60d', interval='1h')

        if len(df_raw) < 100:
            print(f"  Insufficient data for {sym}", flush=True)
            continue

        print(f"  {len(df_raw)} bars ready. Optimizing...", flush=True)
        df_1h = compute_indicators(df_raw)

        df_4h_raw = df_raw.resample('4h').agg({
            'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
        }).dropna()
        df_4h = compute_indicators(df_4h_raw)

        df_4h_closed = df_4h[['rsi']].copy()
        df_4h_closed['closed_at'] = df_4h.index + pd.Timedelta(hours=4)
        df_4h_closed['closed_at'] = df_4h_closed['closed_at'].astype(df_1h.index.dtype)
        df_4h_closed = df_4h_closed.rename(columns={'rsi': 'rsi_4h'}).sort_values('closed_at')

        df_1h_sorted = df_1h.sort_index()
        merged = pd.merge_asof(df_1h_sorted, df_4h_closed, left_index=True, right_on='closed_at', direction='backward')
        merged.index = df_1h_sorted.index
        df = merged

        pip_val = info['pip_value']
        pip_conv = 1.0 if info['quote'] == 'JPY' else 150.0

        best = None
        for sl_m in [1.5, 1.8, 2.0, 2.5]:
            for adx_t in [20.0, 22.0, 25.0]:
                for min_p in [15, 25, 40, 60]:
                    for rr in [1.5, 1.8]:
                        res = fast_backtest(df, pip_val, pip_conv, sl_m, min_p, adx_t, rr)
                        if res['trades'] >= 10 and res['win_rate'] >= 50.0:
                            score = res['pf'] * 10 + res['win_rate'] + (res['net_pnl'] / 1000.0)
                            if best is None or score > best['score']:
                                best = {
                                    **res,
                                    'symbol': sym,
                                    'name': info['name'],
                                    'quote': info['quote'],
                                    'type': info['type'],
                                    'sl_multiplier': sl_m,
                                    'min_pips': min_p,
                                    'adx_threshold': adx_t,
                                    'risk_reward': rr,
                                    'score': score
                                }

        if best:
            results.append(best)
            print(f"  -> Best for {sym}: Trades={best['trades']}, WinRate={best['win_rate']}%, NetPnL={best['net_pnl']:+,.0f}円, PF={best['pf']} (SL:{best['sl_multiplier']}x, ADX:{best['adx_threshold']}, RR:1:{best['risk_reward']})", flush=True)
        else:
            print(f"  -> {sym}: No stable setup with WinRate>=50% and Trades>=10 found", flush=True)

    # Sort results by PF & WinRate
    results.sort(key=lambda x: (x['win_rate'] >= 60.0, x['pf'], x['net_pnl']), reverse=True)

    print("\n" + "="*95, flush=True)
    print(f"{'Rank':<4} | {'Symbol':<8} | {'Name':<22} | {'Trades':<6} | {'WinRate':<8} | {'Net PnL':<12} | {'PF':<6} | {'Best Settings'}", flush=True)
    print("="*95, flush=True)
    for idx, r in enumerate(results, 1):
        setting_str = f"SL:{r['sl_multiplier']}x, ADX:{r['adx_threshold']}, RR:1:{r['risk_reward']}"
        print(f"#{idx:<3} | {r['symbol']:<8} | {r['name']:<22} | {r['trades']:<6} | {r['win_rate']:<7.1f}% | {r['net_pnl']:+10,.0f}円 | {r['pf']:<6.2f} | {setting_str}", flush=True)
    print("="*95, flush=True)
