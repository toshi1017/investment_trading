import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import yfinance as yf
import pandas as pd
import numpy as np
import ta
from trading_engine import compute_indicators

DATA_CACHE = {}

def get_df(ticker, lookback=700):
    if ticker not in DATA_CACHE:
        print(f"Downloading {ticker}...")
        raw = yf.download(ticker, period='60d', interval='1h', progress=False)
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = raw.columns.get_level_values(0)
        raw = raw.dropna()
        DATA_CACHE[ticker] = compute_indicators(raw)
    return DATA_CACHE[ticker].tail(lookback).copy()

def backtest_from_df(pair_symbol, df, pip_value, quote_curr, sl_mult, min_pips, adx_thresh):
    balance = 100000.0
    initial_balance = balance
    risk_pct = 1.5
    trades = []
    active_pos = None

    for i in range(50, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i - 1]
        price = float(current_bar['Close'])

        if active_pos:
            pos_type = active_pos['type']
            sl = active_pos['sl']
            tp = active_pos['tp']
            units = active_pos['units']
            entry_p = active_pos['entry_price']

            is_closed = False
            exit_p = price
            pnl_jpy = 0.0

            if pos_type == 'BUY':
                if price <= sl:
                    is_closed = True
                    exit_p = sl
                    pip_diff = exit_p - entry_p
                    pnl_quote = pip_diff * units
                    pnl_jpy = pnl_quote if quote_curr == 'JPY' else (pnl_quote * (150.0 if quote_curr == 'USD' else 110.0))
                elif price >= tp:
                    is_closed = True
                    exit_p = tp
                    pip_diff = exit_p - entry_p
                    pnl_quote = pip_diff * units
                    pnl_jpy = pnl_quote if quote_curr == 'JPY' else (pnl_quote * (150.0 if quote_curr == 'USD' else 110.0))
            elif pos_type == 'SELL':
                if price >= sl:
                    is_closed = True
                    exit_p = sl
                    pip_diff = entry_p - exit_p
                    pnl_quote = pip_diff * units
                    pnl_jpy = pnl_quote if quote_curr == 'JPY' else (pnl_quote * (150.0 if quote_curr == 'USD' else 110.0))
                elif price <= tp:
                    is_closed = True
                    exit_p = tp
                    pip_diff = entry_p - exit_p
                    pnl_quote = pip_diff * units
                    pnl_jpy = pnl_quote if quote_curr == 'JPY' else (pnl_quote * (150.0 if quote_curr == 'USD' else 110.0))

            if is_closed:
                balance += pnl_jpy
                trades.append({
                    'type': pos_type,
                    'pnl_jpy': pnl_jpy,
                    'win': pnl_jpy > 0
                })
                active_pos = None

        if not active_pos:
            c_price = float(current_bar['Close'])
            ema_50 = float(current_bar['ema_50'])
            ema_200 = float(current_bar['ema_200'])
            ema_slope = float(current_bar['ema_50_slope'])
            macd = float(current_bar['macd_line'])
            macd_sig = float(current_bar['macd_signal'])
            macd_hist = float(current_bar['macd_hist'])
            prev_macd = float(prev_bar['macd_line'])
            prev_sig = float(prev_bar['macd_signal'])
            prev_hist = float(prev_bar['macd_hist'])
            rsi = float(current_bar['rsi'])
            atr = float(current_bar['atr']) if not pd.isna(current_bar['atr']) else (price * 0.005)
            adx = float(current_bar['adx']) if not pd.isna(current_bar['adx']) else 25.0

            has_trend = (adx >= adx_thresh)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist > 0)

            is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
            is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            if has_trend and is_bull and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
                sl_dist = max(atr * sl_mult, min_pips * pip_value)
                tp_dist = sl_dist * 1.8
                sl = price - sl_dist
                tp = price + tp_dist
                max_loss = balance * (risk_pct / 100.0)
                pip_conv = 1.0 if quote_curr == 'JPY' else (150.0 if quote_curr == 'USD' else 110.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_pos = {'type': 'BUY', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            elif has_trend and is_bear and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
                sl_dist = max(atr * sl_mult, min_pips * pip_value)
                tp_dist = sl_dist * 1.8
                sl = price + sl_dist
                tp = price - tp_dist
                max_loss = balance * (risk_pct / 100.0)
                pip_conv = 1.0 if quote_curr == 'JPY' else (150.0 if quote_curr == 'USD' else 110.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_pos = {'type': 'SELL', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    tot_trades = len(trades)
    win_rate = (len(wins) / tot_trades * 100) if tot_trades > 0 else 0
    tot_profit = sum(t['pnl_jpy'] for t in wins)
    tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
    pf = round(tot_profit / tot_loss, 2) if tot_loss > 0 else 999.0
    net_pnl = balance - initial_balance

    return {
        'symbol': pair_symbol,
        'adx': adx_thresh,
        'sl_mult': sl_mult,
        'trades': tot_trades,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 1),
        'net_pnl': round(net_pnl, 1),
        'pf': pf
    }

print("=== 1. GBP/USD ADX Sweep (SL mult: 2.0, min_pips: 20) ===")
gbp_df = get_df('GBPUSD=X')
for adx in [18.0, 20.0, 22.0, 23.0, 24.0, 25.0, 26.0, 28.0, 30.0]:
    r = backtest_from_df('GBP/USD', gbp_df, 0.0001, 'USD', 2.0, 20, adx)
    print(f"GBP/USD (ADX {adx:4.1f}): {r['trades']:2d}戦 {r['wins']:2d}勝{r['losses']:2d}敗 (勝率 {r['win_rate']:4.1f}%) | 損益: {r['net_pnl']:+8.1f}円 | PF: {r['pf']:4.2f}")

print("\n=== 2. Potential Alternative Candidates ===")
candidates = [
    ('AUD/USD', 'AUDUSD=X', 0.0001, 'USD', 1.8, 15, '豪ドル/米ドル'),
    ('USD/CHF', 'USDCHF=X', 0.0001, 'CHF', 1.8, 15, '米ドル/スイスフラン'),
    ('EUR/JPY', 'EURJPY=X', 0.01, 'JPY', 2.0, 25, 'ユーロ/円'),
    ('USD/JPY', 'USDJPY=X', 0.01, 'JPY', 1.8, 20, '米ドル/円'),
    ('CAD/JPY', 'CADJPY=X', 0.01, 'JPY', 2.0, 25, 'カナダドル/円'),
    ('CHF/JPY', 'CHFJPY=X', 0.01, 'JPY', 2.0, 25, 'スイスフラン/円')
]

for sym, ticker, pip_val, quote, sl_m, min_p, name in candidates:
    try:
        df = get_df(ticker)
        for adx in [18.0, 20.0, 22.0, 24.0]:
            r = backtest_from_df(sym, df, pip_val, quote, sl_m, min_p, adx)
            print(f"{sym:8} (ADX {adx:4.1f}): {r['trades']:2d}戦 {r['wins']:2d}勝{r['losses']:2d}敗 (勝率 {r['win_rate']:4.1f}%) | 損益: {r['net_pnl']:+8.1f}円 | PF: {r['pf']:4.2f} [{name}]")
    except Exception as e:
        print(f"{sym:8}: Error {e}")
