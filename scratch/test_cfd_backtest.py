import sys
import os
import pandas as pd
import numpy as np
import yfinance as yf
import ta

sys.stdout.reconfigure(encoding='utf-8')

# Candidate CFD configurations
CFD_CANDIDATES = {
    'GOLD': {
        'ticker': 'GC=F',
        'name': '金 (Gold / XAU)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_commodity',
        'pip_value': 0.1,
        'min_pips': 15,
        'sl_multiplier': 1.8,
        'adx_threshold': 20.0,
        'leverage': 20.0,
        'decimals': 2,
        'unit_name': 'oz',
        'icon': 'fa-solid fa-coins',
        'badge_color': '#eab308'
    },
    'OIL': {
        'ticker': 'CL=F',
        'name': 'WTI原油 (Crude Oil)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_commodity',
        'pip_value': 0.01,
        'min_pips': 20,
        'sl_multiplier': 1.8,
        'adx_threshold': 22.0,
        'leverage': 20.0,
        'decimals': 2,
        'unit_name': 'バレル',
        'icon': 'fa-solid fa-droplet',
        'badge_color': '#334155'
    },
    'SILVER': {
        'ticker': 'SI=F',
        'name': '銀 (Silver / XAG)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_commodity',
        'pip_value': 0.01,
        'min_pips': 20,
        'sl_multiplier': 2.0,
        'adx_threshold': 22.0,
        'leverage': 20.0,
        'decimals': 3,
        'unit_name': 'oz',
        'icon': 'fa-solid fa-gem',
        'badge_color': '#94a3b8'
    },
    'US100': {
        'ticker': 'NQ=F',
        'name': 'ナスダック100 (US Tech 100)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_index',
        'pip_value': 1.0,
        'min_pips': 25,
        'sl_multiplier': 1.8,
        'adx_threshold': 20.0,
        'leverage': 10.0,
        'decimals': 1,
        'unit_name': '単位',
        'icon': 'fa-solid fa-chart-line',
        'badge_color': '#6366f1'
    },
    'US500': {
        'ticker': 'ES=F',
        'name': 'S&P 500 (US 500)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_index',
        'pip_value': 0.25,
        'min_pips': 15,
        'sl_multiplier': 1.8,
        'adx_threshold': 20.0,
        'leverage': 10.0,
        'decimals': 2,
        'unit_name': '単位',
        'icon': 'fa-solid fa-building-columns',
        'badge_color': '#3b82f6'
    },
    'US30': {
        'ticker': 'YM=F',
        'name': 'NYダウ (Wall Street 30)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_index',
        'pip_value': 1.0,
        'min_pips': 30,
        'sl_multiplier': 1.8,
        'adx_threshold': 20.0,
        'leverage': 10.0,
        'decimals': 1,
        'unit_name': '単位',
        'icon': 'fa-solid fa-city',
        'badge_color': '#0ea5e9'
    },
    'JP225': {
        'ticker': 'NIY=F',
        'name': '日経225 (Japan 225)',
        'quote_currency': 'JPY',
        'asset_type': 'cfd_index',
        'pip_value': 5.0,
        'min_pips': 50,
        'sl_multiplier': 1.8,
        'adx_threshold': 20.0,
        'leverage': 10.0,
        'decimals': 0,
        'unit_name': '単位',
        'icon': 'fa-solid fa-sun',
        'badge_color': '#ef4444'
    },
    'NATGAS': {
        'ticker': 'NG=F',
        'name': '天然ガス (Natural Gas)',
        'quote_currency': 'USD',
        'asset_type': 'cfd_commodity',
        'pip_value': 0.001,
        'min_pips': 20,
        'sl_multiplier': 2.0,
        'adx_threshold': 25.0,
        'leverage': 20.0,
        'decimals': 3,
        'unit_name': 'mmBtu',
        'icon': 'fa-solid fa-fire',
        'badge_color': '#f97316'
    }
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

def run_cfd_backtest(symbol, info, lookback=1000):
    t = yf.Ticker(info['ticker'])
    df_raw = t.history(period='60d', interval='1h')
    if len(df_raw) < 100:
        return None

    df_1h = compute_indicators(df_raw)
    
    # 4H data for anti-reversal filter (resample from 1h or fetch)
    df_4h_raw = df_raw.resample('4h').agg({
        'Open': 'first',
        'High': 'max',
        'Low': 'min',
        'Close': 'last',
        'Volume': 'sum'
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
    pip_conv = 1.0 if info['quote_currency'] == 'JPY' else 150.0
    leverage = info['leverage']
    sl_mult = info['sl_multiplier']
    min_pips = info['min_pips']
    adx_thresh = info['adx_threshold']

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
                active_position['exit_price'] = exit_price
                active_position['exit_time'] = bar_time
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
                tp_dist = sl_dist * 1.5
                sl = price - sl_dist
                tp = price + tp_dist
                max_loss = balance * (1.5 / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(0.1, round(max_loss / loss_per_u, 2)) if loss_per_u > 0 else 1.0
                active_position = {'type': 'BUY', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            elif has_trend_strength and is_bear_trend and macd_cross_down and (38 <= rsi <= 60) and pass_sell_4h:
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.5
                sl = price + sl_dist
                tp = price - tp_dist
                max_loss = balance * (1.5 / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(0.1, round(max_loss / loss_per_u, 2)) if loss_per_u > 0 else 1.0
                active_position = {'type': 'SELL', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

    wins = [t for t in trades if t['pnl_jpy'] > 0]
    losses = [t for t in trades if t['pnl_jpy'] < 0]
    win_rate = round(len(wins) / len(trades) * 100, 1) if trades else 0.0
    tot_prof = sum(t['pnl_jpy'] for t in wins)
    tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
    pf = round(tot_prof / tot_loss, 2) if tot_loss > 0 else (999.0 if tot_prof > 0 else 0.0)
    net_pnl = balance - initial_balance

    return {
        'symbol': symbol,
        'name': info['name'],
        'trades': len(trades),
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': win_rate,
        'net_pnl': round(net_pnl, 1),
        'pf': pf,
        'final_balance': round(balance, 1)
    }

print("Running Backtest on all candidate CFD instruments (Last 60 days 1h data)...")
results = []
for sym, info in CFD_CANDIDATES.items():
    res = run_cfd_backtest(sym, info)
    if res:
        results.append(res)

# Sort by profit factor & win rate
results.sort(key=lambda x: (x['win_rate'] >= 60.0, x['pf'], x['net_pnl']), reverse=True)

print("\n" + "="*80)
print(f"{'Symbol':<10} | {'Name':<22} | {'Trades':<6} | {'WinRate':<8} | {'Net PnL':<12} | {'ProfitFactor'}")
print("="*80)
for r in results:
    print(f"{r['symbol']:<10} | {r['name']:<22} | {r['trades']:<6} | {r['win_rate']:<7.1f}% | {r['net_pnl']:+10,.0f}円 | {r['pf']:<6.2f}")
print("="*80)
