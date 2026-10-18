import sys
import os
sys.path.insert(0, os.path.abspath('.'))
import yfinance as yf
import pandas as pd
from trading_engine import SUPPORTED_PAIRS, compute_indicators, run_backtest

# Let's test EUR/USD and USD/JPY over 700 bars (~2 months), 2200 bars (~6 months), 4400 bars (~12 months)
# Note that in trading_engine.py, fetch_pair_data currently uses period='60d' for 1h!
# Let's test with custom period to see what happens over 6m and 12m.

def test_long_period(sym, period_str, limit_bars):
    pair_info = SUPPORTED_PAIRS[sym]
    ticker = pair_info['ticker']
    raw = yf.download(ticker, period=period_str, interval='1h', progress=False)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.dropna().tail(limit_bars)
    df = compute_indicators(raw)
    
    # Run backtest logic directly on df
    balance = 100000.0
    initial_balance = balance
    risk_pct = 1.5
    trades = []
    active_pos = None
    sl_mult = pair_info['sl_multiplier']
    min_pips = pair_info['min_pips']
    adx_thresh = pair_info['adx_threshold']
    pip_val = pair_info['pip_value']
    quote_curr = pair_info['quote_currency']
    pip_conv = 1.0 if quote_curr == 'JPY' else 150.0

    for i in range(60, len(df)):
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
                    pnl_jpy = pip_diff * units * pip_conv
                elif price >= tp:
                    is_closed = True
                    exit_p = tp
                    pip_diff = exit_p - entry_p
                    pnl_jpy = pip_diff * units * pip_conv
            elif pos_type == 'SELL':
                if price >= sl:
                    is_closed = True
                    exit_p = sl
                    pip_diff = entry_p - exit_p
                    pnl_jpy = pip_diff * units * pip_conv
                elif price <= tp:
                    is_closed = True
                    exit_p = tp
                    pip_diff = entry_p - exit_p
                    pnl_jpy = pip_diff * units * pip_conv

            if is_closed:
                balance += pnl_jpy
                trades.append({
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
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

            is_bull = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
            is_bear = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            if has_trend and is_bull and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price - sl_dist
                tp = price + tp_dist
                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                active_pos = {'type': 'BUY', 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            elif has_trend and is_bear and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price + sl_dist
                tp = price - tp_dist
                max_loss = balance * (risk_pct / 100.0)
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
        'symbol': sym,
        'period': period_str,
        'bars': len(df),
        'trades': tot_trades,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 1),
        'net_pnl': round(net_pnl, 1),
        'pf': pf
    }

print("=== Testing Periods: 2 Months (700 bars), 6 Months (2200 bars), 12 Months (4400 bars) ===")
for p_name, p_str, bars in [("2ヶ月 (700本)", "60d", 700), ("6ヶ月 (約2200本)", "180d", 2200), ("12ヶ月 (約4400本)", "365d", 4400)]:
    print(f"\n--- {p_name} ---")
    tot_pnl = 0.0
    tot_t = 0
    tot_w = 0
    tot_l = 0
    for sym in ['EUR/USD', 'USD/JPY', 'USD/CAD', 'NZD/USD', 'AUD/JPY']:
        r = test_long_period(sym, p_str, bars)
        print(f"{sym:8}: {r['trades']:2d}戦 {r['wins']:2d}勝{r['losses']:2d}敗 (勝率 {r['win_rate']:4.1f}%) | 損益: {r['net_pnl']:+9.1f}円 | PF: {r['pf']:4.2f}")
        tot_pnl += r['net_pnl']
        tot_t += r['trades']
        tot_w += r['wins']
        tot_l += r['losses']
    wr = round(tot_w / tot_t * 100, 1) if tot_t > 0 else 0
    print(f">> 合計: {tot_t}戦 {tot_w}勝 {tot_l}敗 (勝率 {wr}%) | 純損益: {tot_pnl:+9.1f}円")
