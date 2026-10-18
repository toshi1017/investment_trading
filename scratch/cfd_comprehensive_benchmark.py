import sys
import os
import pandas as pd
import numpy as np
import yfinance as yf
import ta

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)

# Broad list of candidate CFDs
candidates = {
    # 指数
    'US500': {'ticker': 'ES=F', 'name': 'S&P 500', 'pip_value': 0.25, 'pip_conv': 150.0, 'type': 'index'},
    'US100': {'ticker': 'NQ=F', 'name': 'ナスダック100', 'pip_value': 1.0, 'pip_conv': 150.0, 'type': 'index'},
    'US30': {'ticker': 'YM=F', 'name': 'NYダウ30', 'pip_value': 1.0, 'pip_conv': 150.0, 'type': 'index'},
    'JP225': {'ticker': 'NIY=F', 'name': '日経225(CME円)', 'pip_value': 5.0, 'pip_conv': 1.0, 'type': 'index'},
    'JP225_USD': {'ticker': 'NK=F', 'name': '日経225(大証/USD)', 'pip_value': 5.0, 'pip_conv': 150.0, 'type': 'index'},
    # 貴金属・商品
    'GOLD': {'ticker': 'GC=F', 'name': '金先物', 'pip_value': 0.1, 'pip_conv': 150.0, 'type': 'commodity'},
    'SILVER': {'ticker': 'SI=F', 'name': '銀先物', 'pip_value': 0.01, 'pip_conv': 150.0, 'type': 'commodity'},
    'COPPER': {'ticker': 'HG=F', 'name': '銅先物', 'pip_value': 0.0005, 'pip_conv': 150.0, 'type': 'commodity'},
    'PLATINUM': {'ticker': 'PL=F', 'name': 'プラチナ', 'pip_value': 0.1, 'pip_conv': 150.0, 'type': 'commodity'},
    'OIL': {'ticker': 'CL=F', 'name': 'WTI原油', 'pip_value': 0.01, 'pip_conv': 150.0, 'type': 'commodity'},
    'BRENT': {'ticker': 'BZ=F', 'name': 'ブレント原油', 'pip_value': 0.01, 'pip_conv': 150.0, 'type': 'commodity'},
    'NATGAS': {'ticker': 'NG=F', 'name': '天然ガス', 'pip_value': 0.001, 'pip_conv': 150.0, 'type': 'commodity'},
}

print("=== Downloading 730d (2 years) 1h data for all candidates ===")
data_cache = {}

for sym, info in candidates.items():
    try:
        df = yf.download(info['ticker'], period='730d', interval='1h', progress=False, auto_adjust=True)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[['Open', 'High', 'Low', 'Close']].dropna()
        if len(df) < 500:
            print(f"Skipping {sym}: only {len(df)} bars")
            continue
        c = df['Close']
        df['ema_20'] = ta.trend.EMAIndicator(c, window=20).ema_indicator()
        df['ema_50'] = ta.trend.EMAIndicator(c, window=50).ema_indicator()
        df['ema_200'] = ta.trend.EMAIndicator(c, window=200).ema_indicator()
        df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)
        macd_ind = ta.trend.MACD(c, window_slow=26, window_fast=12, window_sign=9)
        df['macd_line'] = macd_ind.macd()
        df['macd_signal'] = macd_ind.macd_signal()
        df['rsi'] = ta.momentum.RSIIndicator(c, window=14).rsi()
        df['atr'] = ta.volatility.AverageTrueRange(df['High'], df['Low'], c, window=14).average_true_range()
        df['adx'] = ta.trend.ADXIndicator(df['High'], df['Low'], c, window=14).adx()

        # 4H RSI
        df_4h = df[['Close']].resample('4h').last().dropna()
        rsi_4h_series = ta.momentum.RSIIndicator(df_4h['Close'], window=14).rsi()
        df['rsi_4h'] = rsi_4h_series.reindex(df.index, method='ffill').fillna(50.0)

        df = df.dropna()
        data_cache[sym] = df
        print(f"Loaded {sym} ({info['name']}): {len(df)} bars (from {df.index[0].date()} to {df.index[-1].date()})")
    except Exception as e:
        print(f"Error loading {sym}: {e}")

def simulate_fast(df, pip_val, pip_conv, sl_m=2.0, adx_t=20.0, rr=1.5, rsi_4h_guard=True):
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
    wins, losses = 0, 0
    tot_prof, tot_loss = 0.0, 0.0
    trades_count = 0
    peak = balance
    max_dd = 0.0

    active_type = 0  # 1 for BUY, -1 for SELL
    sl, tp, units, entry_p = 0.0, 0.0, 0.0, 0.0

    n = len(closes)
    for i in range(60, n):
        c_price = closes[i]
        high = highs[i]
        low = lows[i]

        if active_type != 0:
            closed = False
            exit_p = 0.0
            if active_type == 1:
                if low <= sl:
                    closed, exit_p = True, sl
                elif high >= tp:
                    closed, exit_p = True, tp
            else:
                if high >= sl:
                    closed, exit_p = True, sl
                elif low <= tp:
                    closed, exit_p = True, tp

            if closed:
                diff = (exit_p - entry_p) if active_type == 1 else (entry_p - exit_p)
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

                if balance > peak:
                    peak = balance
                dd = (peak - balance) / peak * 100.0
                if dd > max_dd:
                    max_dd = dd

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

                pass_4h_buy = (rsi4h < 70.0) if rsi_4h_guard else True
                pass_4h_sell = (rsi4h > 30.0) if rsi_4h_guard else True

                is_bull = (c_price > ema200 or c_price > ema50) and (slope >= -0.01) and (ema20 >= ema50)
                is_bear = (c_price < ema200 or c_price < ema50) and (slope <= 0.01) and (ema20 <= ema50)

                atr = atrs[i] if not np.isnan(atrs[i]) else (c_price * 0.005)

                if is_bull and gc and (40.0 <= rsi <= 62.0) and pass_4h_buy:
                    sl_dist = atr * sl_m
                    tp_dist = sl_dist * rr
                    sl = c_price - sl_dist
                    tp = c_price + tp_dist
                    max_l = balance * 0.015
                    l_per_u = sl_dist * pip_conv
                    units = max(0.1, round(max_l / l_per_u, 3)) if l_per_u > 0 else 1.0
                    entry_p = c_price
                    active_type = 1

                elif is_bear and dc and (38.0 <= rsi <= 60.0) and pass_4h_sell:
                    sl_dist = atr * sl_m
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
        'net_pnl': net_pnl,
        'win_rate': win_rate,
        'pf': pf,
        'trades': trades_count,
        'wins': wins,
        'losses': losses,
        'max_dd': max_dd
    }

print("\n" + "=" * 85)
print("【全CFD候補の期間別成績一括比較 (標準パラメータ: SL=2.0x, ADX=20, RR=1:1.5)】")
print("=" * 85)

periods = [
    (700, "2ヶ月(700本)"),
    (2200, "6ヶ月(2200本)"),
    (4400, "12ヶ月(4400本)"),
    (8800, "24ヶ月(全期間)")
]

for sym, df_full in data_cache.items():
    print(f"\n▼ 銘柄: {sym} ({candidates[sym]['name']})")
    print(f"{'期間':<14} | {'純損益(円)':<11} | {'勝率':<8} | {'PF':<6} | {'取引数':<6} | {'勝/負':<6} | {'MaxDD':<7}")
    print("-" * 68)
    for bars, label in periods:
        df_sub = df_full.iloc[-bars:] if len(df_full) >= bars else df_full
        res = simulate_fast(
            df_sub,
            pip_val=candidates[sym]['pip_value'],
            pip_conv=candidates[sym]['pip_conv'],
            sl_m=2.0,
            adx_t=20.0,
            rr=1.5,
            rsi_4h_guard=True
        )
        sign = '+' if res['net_pnl'] >= 0 else ''
        print(f"{label:<14} | {sign}{res['net_pnl']:>9.0f}円 | {res['win_rate']:>6.1f}% | {res['pf']:>5.2f} | {res['trades']:>4}回 | {res['wins']}/{res['losses']:<4} | {res['max_dd']:>5.1f}%")
