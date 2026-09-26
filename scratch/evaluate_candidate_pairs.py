"""
Evaluate Candidate Currency Pairs for Low-Risk Strategy
"""
import sys
import os
import yfinance as yf
import pandas as pd
import numpy as np
import ta

# Candidate pairs dictionary
CANDIDATE_PAIRS = {
    # Current pairs
    'USD/JPY': {'yf_ticker': 'USDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドル円'},
    'EUR/USD': {'yf_ticker': 'EURUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドルストレート'},
    'AUD/JPY': {'yf_ticker': 'AUDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'sl_mult': 2.0, 'min_pips': 25, 'type': 'クロス円'},
    'EUR/JPY': {'yf_ticker': 'EURJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'sl_mult': 2.0, 'min_pips': 25, 'type': 'クロス円'},
    'MXN/JPY': {'yf_ticker': 'MXNJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'sl_mult': 1.8, 'min_pips': 15, 'type': '高金利通貨'},
    
    # New candidate pairs
    'GBP/USD': {'yf_ticker': 'GBPUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'sl_mult': 1.6, 'min_pips': 18, 'type': 'ドルストレート(ポンド)'},
    'AUD/USD': {'yf_ticker': 'AUDUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドルストレート(豪ドル)'},
    'USD/CAD': {'yf_ticker': 'USDCAD=X', 'pip_value': 0.0001, 'quote_currency': 'CAD', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドルストレート(カナダ)'},
    'USD/CHF': {'yf_ticker': 'USDCHF=X', 'pip_value': 0.0001, 'quote_currency': 'CHF', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドルストレート(スイス)'},
    'NZD/USD': {'yf_ticker': 'NZDUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'sl_mult': 1.5, 'min_pips': 15, 'type': 'ドルストレート(NZ)'},
    'GBP/JPY': {'yf_ticker': 'GBPJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'sl_mult': 2.2, 'min_pips': 30, 'type': 'クロス円(ポンド円)'},
}

def fetch_data(ticker, lookback=700):
    raw = yf.download(ticker, period='60d', interval='1h', progress=False)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.dropna()
    return raw.tail(lookback)

def compute_indicators(df):
    df = df.copy()
    close = df['Close']
    df['ema_20'] = ta.trend.EMAIndicator(close, window=20).ema_indicator()
    df['ema_50'] = ta.trend.EMAIndicator(close, window=50).ema_indicator()
    df['ema_200'] = ta.trend.EMAIndicator(close, window=200).ema_indicator()
    df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)

    macd_ind = ta.trend.MACD(close, window_slow=26, window_fast=12, window_sign=9)
    df['macd_line'] = macd_ind.macd()
    df['macd_signal'] = macd_ind.macd_signal()
    df['macd_hist'] = macd_ind.macd_diff()

    df['rsi'] = ta.momentum.RSIIndicator(close, window=14).rsi()
    df['atr'] = ta.volatility.AverageTrueRange(df['High'], df['Low'], close, window=14).average_true_range()
    
    adx_ind = ta.trend.ADXIndicator(df['High'], df['Low'], close, window=14)
    df['adx'] = adx_ind.adx()
    return df

def test_pair(symbol, info, lookback=700):
    df = fetch_data(info['yf_ticker'], lookback=lookback)
    df = compute_indicators(df)
    
    pip_val = info['pip_value']
    is_jpy_quote = (info['quote_currency'] == 'JPY')
    quote_curr = info['quote_currency']
    sl_mult = info['sl_mult']
    min_pips = info['min_pips']
    initial_balance = 100000.0
    risk_pct = 1.5
    balance = initial_balance
    trades = []
    active_pos = None

    for i in range(60, len(df)):
        sub = df.iloc[:i+1]
        cur = sub.iloc[-1]
        prev = sub.iloc[-2]
        prev2 = sub.iloc[-3]
        price = float(cur['Close'])
        high = float(cur['High'])
        low = float(cur['Low'])
        bar_time = cur.name.strftime('%Y-%m-%d %H:%M')

        # Check exits
        if active_pos is not None:
            pt = active_pos['type']
            sl = active_pos['sl']
            tp = active_pos['tp']
            units = active_pos['units']
            ep = active_pos['entry_price']
            closed = False
            xp = None
            reason = None

            if pt == 'BUY':
                if low <= sl:
                    closed, xp, reason = True, sl, 'SL (損切り)'
                elif high >= tp:
                    closed, xp, reason = True, tp, 'TP (利確)'
            else:
                if high >= sl:
                    closed, xp, reason = True, sl, 'SL (損切り)'
                elif low <= tp:
                    closed, xp, reason = True, tp, 'TP (利確)'

            if closed:
                diff = (xp - ep) if pt == 'BUY' else (ep - xp)
                # JPY conversion
                if is_jpy_quote:
                    pnl_jpy = diff * units
                elif quote_curr == 'USD':
                    pnl_jpy = diff * units * 150.0 # USD/JPY ~ 150
                elif quote_curr == 'CAD':
                    pnl_jpy = diff * units * 110.0 # CAD/JPY ~ 110
                elif quote_curr == 'CHF':
                    pnl_jpy = diff * units * 170.0 # CHF/JPY ~ 170
                else:
                    pnl_jpy = diff * units * 150.0

                pnl_jpy = round(pnl_jpy, 0)
                balance += pnl_jpy
                trades.append({
                    'type': pt, 'entry_price': ep, 'exit_price': xp,
                    'pnl_jpy': pnl_jpy, 'reason': reason
                })
                active_pos = None
                continue

        # Check entries on CLOSED bar (prev)
        c_close = float(prev['Close'])
        ema_50 = float(prev['ema_50'])
        ema_200 = float(prev['ema_200'])
        ema_slope = float(prev['ema_50_slope'])
        macd = float(prev['macd_line'])
        macd_sig = float(prev['macd_signal'])
        macd_hist = float(prev['macd_hist'])
        prev_macd_hist = float(prev2['macd_hist'])
        rsi = float(prev['rsi'])
        atr = float(prev['atr'])
        adx = float(prev['adx'])

        has_trend = (adx >= 20.0)
        is_bull = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (ema_slope >= -0.01)
        is_bear = (c_close < ema_200 or (c_close < ema_50 and ema_50 <= ema_200)) and (ema_slope <= 0.01)
        macd_buy = (macd > macd_sig and (macd_hist > prev_macd_hist or macd_hist > 0))
        macd_sell = (macd < macd_sig and (macd_hist < prev_macd_hist or macd_hist < 0))

        if active_pos is None:
            if has_trend and is_bull and macd_buy and (40 <= rsi <= 62):
                sl_d = max(atr * sl_mult, min_pips * pip_val)
                tp_d = sl_d * 1.8
                sl = price - sl_d
                tp = price + tp_d
                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_d if is_jpy_quote else (sl_d * (150.0 if quote_curr == 'USD' else 110.0))
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_pos = {'type': 'BUY', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}
            elif has_trend and is_bear and macd_sell and (38 <= rsi <= 60):
                sl_d = max(atr * sl_mult, min_pips * pip_val)
                tp_d = sl_d * 1.8
                sl = price + sl_d
                tp = price - tp_d
                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_d if is_jpy_quote else (sl_d * (150.0 if quote_curr == 'USD' else 110.0))
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_pos = {'type': 'SELL', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

    total_t = len(trades)
    wins = [t for t in trades if t['pnl_jpy'] > 0]
    losses = [t for t in trades if t['pnl_jpy'] < 0]
    win_count = len(wins)
    loss_count = len(losses)
    wr = round(win_count / total_t * 100, 1) if total_t > 0 else 0.0
    tot_p = sum(t['pnl_jpy'] for t in wins)
    tot_l = abs(sum(t['pnl_jpy'] for t in losses))
    pf = round(tot_p / tot_l, 2) if tot_l > 0 else (999.0 if tot_p > 0 else 0.0)
    net_pnl = balance - initial_balance

    return {
        'symbol': symbol,
        'type': info['type'],
        'net_pnl': net_pnl,
        'trades': total_t,
        'wins': win_count,
        'losses': loss_count,
        'win_rate': wr,
        'pf': pf
    }

if __name__ == '__main__':
    results = []
    print(f"{'銘柄':8} | {'タイプ':18} | {'損益(JPY)':12} | {'勝率':7} | {'PF':5} | {'取引数'}")
    print("-" * 65)
    for sym, info in CANDIDATE_PAIRS.items():
        try:
            res = test_pair(sym, info, lookback=700)
            results.append(res)
            print(f"{res['symbol']:8} | {res['type']:18} | {res['net_pnl']:+10.1f} 円 | {res['win_rate']:5.1f}% | {res['pf']:4.2f} | {res['trades']:2d}戦{res['wins']:2d}勝{res['losses']:2d}敗")
        except Exception as e:
            print(f"{sym:8} | ERROR: {e}")

    # Rank by Profitability & PF
    print("\n\n=== 損益・PF ランキング ===")
    results.sort(key=lambda x: (x['net_pnl'], x['pf']), reverse=True)
    for i, r in enumerate(results, 1):
        print(f"{i:2d}. {r['symbol']:8} ({r['type']:18}): 損益 {r['net_pnl']:+10.1f} 円 (勝率 {r['win_rate']:5.1f}%, PF {r['pf']:4.2f}, {r['trades']}戦)")
