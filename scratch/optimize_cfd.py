import sys
import os
import pandas as pd
import numpy as np
import yfinance as yf
import ta

sys.stdout.reconfigure(encoding='utf-8')

# Let's test 730d (2-year) 1h data for CFD instruments
tickers_to_test = {
    'GOLD': {'ticker': 'GC=F', 'name': '金 (Gold / XAU)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.1, 'leverage': 20.0},
    'SILVER': {'ticker': 'SI=F', 'name': '銀 (Silver / XAG)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0},
    'OIL': {'ticker': 'CL=F', 'name': 'WTI原油 (Crude Oil)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.01, 'leverage': 20.0},
    'US500': {'ticker': 'ES=F', 'name': 'S&P 500 (US 500)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 0.25, 'leverage': 10.0},
    'US100': {'ticker': 'NQ=F', 'name': 'ナスダック100 (US Tech 100)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0},
    'US30': {'ticker': 'YM=F', 'name': 'NYダウ (Wall Street 30)', 'quote': 'USD', 'type': 'cfd_index', 'pip_value': 1.0, 'leverage': 10.0},
    'JP225': {'ticker': 'NIY=F', 'name': '日経225 (Japan 225)', 'quote': 'JPY', 'type': 'cfd_index', 'pip_value': 5.0, 'leverage': 10.0},
    'NATGAS': {'ticker': 'NG=F', 'name': '天然ガス (Natural Gas)', 'quote': 'USD', 'type': 'cfd_commodity', 'pip_value': 0.001, 'leverage': 20.0}
}

print("Fetching 730d data for CFD tickers...")
dfs = {}
for sym, info in tickers_to_test.items():
    try:
        t = yf.Ticker(info['ticker'])
        df = t.history(period='730d', interval='1h')
        if len(df) > 500:
            print(f"  [OK] {sym}: {len(df)} bars fetched.")
            dfs[sym] = df
        else:
            print(f"  [LOW] {sym}: only {len(df)} bars")
    except Exception as e:
        print(f"  [ERR] {sym}: {e}")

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

# Grid search parameters for each instrument to find optimal settings
print("\nRunning Parameter Optimization & Backtest (2-Year History)...")

def test_instrument(sym, df_raw, sl_mult, min_pips, adx_thresh, rr_ratio):
    info = tickers_to_test[sym]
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

    balance = 100000.0
    initial_balance = balance
    trades = []
    active_position = None

    for i in range(60, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i - 1]
        price = float(current_bar['Close'])
        high = float(current_bar['High'])
        low = float(current_bar['Low'])
        bar_time = str(current_bar.name)

        if active_position is not None:
            pos_type = active_position['type']
            sl = active_position['sl']
            tp = active_position['tp']
            units = active_position['units']
            entry_p = active_position['entry_price']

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
                active_position['pnl_jpy'] = round(pnl_jpy, 1)
                trades.append(active_position)
                active_position = None

        if active_position is None:
            c_price = float(current_bar['Close'])
            ema_20 = float(current_bar['ema_20'])
            ema_50 = float(current_bar['ema_50'])
            ema_200 = float(current_bar['ema_200'])
            ema_slope = float(current_bar['ema_50_slope']) if not pd.isna(current_bar['ema_50_slope']) else 0.0

            macd = float(current_bar['macd_line'])
            macd_sig = float(current_bar['macd_signal'])
            prev_macd = float(prev_bar['macd_line'])
            prev_sig = float(prev_bar['macd_signal'])

            rsi = float(current_bar['rsi'])
            atr = float(current_bar['atr']) if not pd.isna(current_bar['atr']) else (price * 0.005)
            adx = float(current_bar['adx']) if not pd.isna(current_bar['adx']) else 25.0
            rsi_4h = float(current_bar['rsi_4h']) if not pd.isna(current_bar['rsi_4h']) else 50.0

            has_trend_strength = (adx >= adx_thresh)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)

            is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01) and (ema_20 >= ema_50)
            is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01) and (ema_20 <= ema_50)

            pass_buy_4h = (rsi_4h < 70.0)
            pass_sell_4h = (rsi_4h > 30.0)

            if has_trend_strength and is_bull_trend and macd_cross_up and (40 <= rsi <= 62) and pass_buy_4h:
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * rr_ratio
                sl = price - sl_dist
                tp = price + tp_dist
                max_loss = balance * (1.5 / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(0.1, round(max_loss / loss_per_u, 3)) if loss_per_u > 0 else 1.0
                active_position = {'type': 'BUY', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            elif has_trend_strength and is_bear_trend and macd_cross_down and (38 <= rsi <= 60) and pass_sell_4h:
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * rr_ratio
                sl = price + sl_dist
                tp = price - tp_dist
                max_loss = balance * (1.5 / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(0.1, round(max_loss / loss_per_u, 3)) if loss_per_u > 0 else 1.0
                active_position = {'type': 'SELL', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

    wins = [t for t in trades if t['pnl_jpy'] > 0]
    losses = [t for t in trades if t['pnl_jpy'] < 0]
    win_rate = round(len(wins) / len(trades) * 100, 1) if trades else 0.0
    tot_prof = sum(t['pnl_jpy'] for t in wins)
    tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
    pf = round(tot_prof / tot_loss, 2) if tot_loss > 0 else (999.0 if tot_prof > 0 else 0.0)
    net_pnl = balance - initial_balance

    return {
        'trades': len(trades),
        'win_rate': win_rate,
        'net_pnl': round(net_pnl, 1),
        'pf': pf,
        'sl_mult': sl_mult,
        'min_pips': min_pips,
        'adx_thresh': adx_thresh,
        'rr_ratio': rr_ratio
    }

best_per_symbol = {}
for sym, df_raw in dfs.items():
    best_res = None
    for sl_m in [1.5, 2.0, 2.5]:
        for min_p in [15, 25, 40]:
            for adx_t in [20.0, 22.0, 25.0]:
                for rr in [1.5, 1.8]:
                    res = test_instrument(sym, df_raw, sl_m, min_p, adx_t, rr)
                    if res['trades'] >= 5: # At least 5 trades in 2 years
                        if best_res is None or (res['pf'] > best_res['pf'] and res['win_rate'] >= 50.0):
                            best_res = res
    if best_res:
        best_per_symbol[sym] = best_res

# Sort and display results
ranked = sorted(best_per_symbol.items(), key=lambda x: (x[1]['win_rate'] >= 60.0, x[1]['pf'], x[1]['net_pnl']), reverse=True)

print("\n" + "="*85)
print(f"{'Rank':<5} | {'Symbol':<8} | {'Name':<22} | {'Trades':<6} | {'WinRate':<8} | {'Net PnL':<12} | {'PF':<6} | {'Params'}")
print("="*85)
for idx, (sym, r) in enumerate(ranked, 1):
    name = tickers_to_test[sym]['name']
    params_str = f"SL:{r['sl_mult']}x, ADX:{r['adx_thresh']}, RR:1:{r['rr_ratio']}"
    print(f"#{idx:<4} | {sym:<8} | {name:<22} | {r['trades']:<6} | {r['win_rate']:<7.1f}% | {r['net_pnl']:+10,.0f}円 | {r['pf']:<6.2f} | {params_str}")
print("="*85)
