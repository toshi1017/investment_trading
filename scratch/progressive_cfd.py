import sys
import os
import pandas as pd
import numpy as np
import yfinance as yf
import ta

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

tickers_to_test = {
    'GOLD': {'ticker': 'GC=F', 'name': '金 (Gold / XAU)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.1, 'leverage': 20.0, 'unit': 'oz', 'icon': 'fa-solid fa-coins'},
    'US500': {'ticker': 'ES=F', 'name': 'S&P 500 (US 500)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 0.25, 'leverage': 10.0, 'unit': '単位', 'icon': 'fa-solid fa-building-columns'},
    'US100': {'ticker': 'NQ=F', 'name': 'ナスダック100 (US Tech 100)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0, 'unit': '単位', 'icon': 'fa-solid fa-chart-line'},
    'US30': {'ticker': 'YM=F', 'name': 'NYダウ (Wall Street 30)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0, 'unit': '単位', 'icon': 'fa-solid fa-city'},
    'JP225': {'ticker': 'NIY=F', 'name': '日経225 (Japan 225)', 'quote': 'JPY', 'type': 'cfd_index', 'pip_value': 5.0, 'leverage': 10.0, 'unit': '単位', 'icon': 'fa-solid fa-sun'},
    'OIL': {'ticker': 'CL=F', 'name': 'WTI原油 (Crude Oil)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0, 'unit': 'バレル', 'icon': 'fa-solid fa-droplet'},
    'SILVER': {'ticker': 'SI=F', 'name': '銀 (Silver / XAG)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0, 'unit': 'oz', 'icon': 'fa-solid fa-gem'},
    'NATGAS': {'ticker': 'NG=F', 'name': '天然ガス (Natural Gas)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.001, 'leverage': 20.0, 'unit': 'mmBtu', 'icon': 'fa-solid fa-fire'}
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

def backtest_one(sym, info):
    print(f"\nAnalyzing {sym} ({info['name']})...", flush=True)
    t = yf.Ticker(info['ticker'])
    df_raw = t.history(period='730d', interval='1h')
    if len(df_raw) < 200:
        # Fallback to 60d if 730d fails
        df_raw = t.history(period='60d', interval='1h')
    
    if len(df_raw) < 100:
        print(f"  Insufficient data for {sym}: {len(df_raw)} bars", flush=True)
        return None

    print(f"  Fetched {len(df_raw)} bars ({df_raw.index[0].strftime('%Y-%m-%d')} ~ {df_raw.index[-1].strftime('%Y-%m-%d')})", flush=True)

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

    best_setup = None

    # Test parameter combinations
    for sl_m in [1.5, 2.0, 2.5]:
        for adx_t in [20.0, 22.0, 25.0]:
            for min_p in [15, 25, 40]:
                for rr in [1.5, 1.8]:
                    balance = 100000.0
                    trades = []
                    active_pos = None

                    for i in range(60, len(df)):
                        bar = df.iloc[i]
                        prev_bar = df.iloc[i - 1]
                        price = float(bar['Close'])
                        high = float(bar['High'])
                        low = float(bar['Low'])
                        bar_time = str(bar.name)

                        if active_pos is not None:
                            pos_type = active_pos['type']
                            sl = active_pos['sl']
                            tp = active_pos['tp']
                            units = active_pos['units']
                            entry_p = active_pos['entry_price']

                            closed = False
                            exit_price = None

                            if pos_type == 'BUY':
                                if low <= sl:
                                    closed = True
                                    exit_price = sl
                                elif high >= tp:
                                    closed = True
                                    exit_price = tp
                            elif pos_type == 'SELL':
                                if high >= sl:
                                    closed = True
                                    exit_price = sl
                                elif low <= tp:
                                    closed = True
                                    exit_price = tp

                            if closed:
                                diff = (exit_price - entry_p) if pos_type == 'BUY' else (entry_p - exit_price)
                                pnl_jpy = diff * units * pip_conv
                                balance += pnl_jpy
                                active_pos['pnl_jpy'] = round(pnl_jpy, 1)
                                trades.append(active_pos)
                                active_pos = None

                        if active_pos is None:
                            c_price = float(bar['Close'])
                            ema_20 = float(bar['ema_20'])
                            ema_50 = float(bar['ema_50'])
                            ema_200 = float(bar['ema_200'])
                            ema_slope = float(bar['ema_50_slope']) if not pd.isna(bar['ema_50_slope']) else 0.0

                            macd = float(bar['macd_line'])
                            macd_sig = float(bar['macd_signal'])
                            prev_macd = float(prev_bar['macd_line'])
                            prev_sig = float(prev_bar['macd_signal'])

                            rsi = float(bar['rsi'])
                            atr = float(bar['atr']) if not pd.isna(bar['atr']) else (price * 0.005)
                            adx = float(bar['adx']) if not pd.isna(bar['adx']) else 25.0
                            rsi_4h = float(bar['rsi_4h']) if not pd.isna(bar['rsi_4h']) else 50.0

                            has_trend = (adx >= adx_t)
                            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
                            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)

                            is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01) and (ema_20 >= ema_50)
                            is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01) and (ema_20 <= ema_50)

                            pass_buy = (rsi_4h < 70.0)
                            pass_sell = (rsi_4h > 30.0)

                            if has_trend and is_bull and macd_cross_up and (40 <= rsi <= 62) and pass_buy:
                                sl_dist = max(atr * sl_m, min_p * pip_val)
                                tp_dist = sl_dist * rr
                                sl = price - sl_dist
                                tp = price + tp_dist
                                max_loss = balance * (1.5 / 100.0)
                                loss_per_u = sl_dist * pip_conv
                                units = max(0.1, round(max_loss / loss_per_u, 3)) if loss_per_u > 0 else 1.0
                                active_pos = {'type': 'BUY', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

                            elif has_trend and is_bear and macd_cross_down and (38 <= rsi <= 60) and pass_sell:
                                sl_dist = max(atr * sl_m, min_p * pip_val)
                                tp_dist = sl_dist * rr
                                sl = price + sl_dist
                                tp = price - tp_dist
                                max_loss = balance * (1.5 / 100.0)
                                loss_per_u = sl_dist * pip_conv
                                units = max(0.1, round(max_loss / loss_per_u, 3)) if loss_per_u > 0 else 1.0
                                active_pos = {'type': 'SELL', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

                    wins = [t for t in trades if t['pnl_jpy'] > 0]
                    losses = [t for t in trades if t['pnl_jpy'] < 0]
                    win_rate = round(len(wins) / len(trades) * 100, 1) if trades else 0.0
                    tot_prof = sum(t['pnl_jpy'] for t in wins)
                    tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
                    pf = round(tot_prof / tot_loss, 2) if tot_loss > 0 else (999.0 if tot_prof > 0 else 0.0)
                    net_pnl = balance - 100000.0

                    if len(trades) >= 5 and win_rate >= 50.0:
                        score = pf * (win_rate / 50.0) + (net_pnl / 1000.0)
                        if best_setup is None or score > best_setup['score']:
                            best_setup = {
                                'symbol': sym,
                                'name': info['name'],
                                'quote': info['quote'],
                                'type': info['type'],
                                'trades': len(trades),
                                'wins': len(wins),
                                'losses': len(losses),
                                'win_rate': win_rate,
                                'net_pnl': round(net_pnl, 1),
                                'pf': pf,
                                'sl_multiplier': sl_m,
                                'min_pips': min_p,
                                'adx_threshold': adx_t,
                                'risk_reward': rr,
                                'pip_value': pip_val,
                                'score': score
                            }

    if best_setup:
        print(f"  -> Best Result for {sym}: Trades={best_setup['trades']}, WinRate={best_setup['win_rate']}%, NetPnL={best_setup['net_pnl']:+,.0f}円, PF={best_setup['pf']}", flush=True)
    else:
        print(f"  -> No profitable setup with WinRate>=50% found for {sym}", flush=True)

    return best_setup

results = []
for sym, info in tickers_to_test.items():
    res = backtest_one(sym, info)
    if res:
        results.append(res)

results.sort(key=lambda x: (x['win_rate'] >= 60.0, x['pf'], x['net_pnl']), reverse=True)

print("\n" + "="*95, flush=True)
print(f"{'Rank':<4} | {'Symbol':<8} | {'Name':<22} | {'Trades':<6} | {'WinRate':<8} | {'Net PnL':<12} | {'PF':<6} | {'Best Settings'}", flush=True)
print("="*95, flush=True)
for idx, r in enumerate(results, 1):
    setting_str = f"SL:{r['sl_multiplier']}x, ADX:{r['adx_threshold']}, RR:1:{r['risk_reward']}"
    print(f"#{idx:<3} | {r['symbol']:<8} | {r['name']:<22} | {r['trades']:<6} | {r['win_rate']:<7.1f}% | {r['net_pnl']:+10,.0f}円 | {r['pf']:<6.2f} | {setting_str}", flush=True)
print("="*95, flush=True)
