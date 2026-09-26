import pandas as pd
import numpy as np
import ta
from trading_engine import SUPPORTED_PAIRS, fetch_pair_data, compute_indicators

def run_optimized_backtest(pair_symbol: str, timeframe: str = '1h', initial_balance: float = 100000.0, risk_pct: float = 1.5, lookback: int = 400):
    df = fetch_pair_data(pair_symbol, timeframe=timeframe, limit=lookback)
    df = compute_indicators(df)
    
    # Add ADX Indicator
    adx_ind = ta.trend.ADXIndicator(df['High'], df['Low'], df['Close'], window=14)
    df['adx'] = adx_ind.adx()
    df['adx_pos'] = adx_ind.adx_pos()
    df['adx_neg'] = adx_ind.adx_neg()
    
    # EMA50 slope
    df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']
    is_jpy_quote = (pair_info['quote_currency'] == 'JPY')

    # Currency specific SL multiplier
    if pair_symbol in ['EUR/JPY', 'AUD/JPY']:
        sl_mult = 2.0  # Wider SL for volatile cross-yen
        min_pips = 25
    elif pair_symbol == 'MXN/JPY':
        sl_mult = 1.8
        min_pips = 15
    else:
        sl_mult = 1.5  # Standard for USD/JPY and EUR/USD
        min_pips = 15

    balance = initial_balance
    equity_curve = []
    trades = []
    active_position = None

    for i in range(60, len(df)):
        sub_df = df.iloc[:i+1]
        current_bar = sub_df.iloc[-1]
        prev_bar = sub_df.iloc[-2]
        prev2_bar = sub_df.iloc[-3]

        price = float(current_bar['Close'])
        high = float(current_bar['High'])
        low = float(current_bar['Low'])
        bar_time = current_bar.name.strftime('%Y-%m-%d %H:%M')

        # Check open position exit
        if active_position is not None:
            pos_type = active_position['type']
            sl = active_position['sl']
            tp = active_position['tp']
            units = active_position['units']
            entry_p = active_position['entry_price']

            closed = False
            exit_price = None
            exit_reason = None

            if pos_type == 'BUY':
                if low <= sl:
                    closed = True
                    exit_price = sl
                    exit_reason = 'STOP_LOSS (損切り)'
                elif high >= tp:
                    closed = True
                    exit_price = tp
                    exit_reason = 'TAKE_PROFIT (利確)'
            elif pos_type == 'SELL':
                if high >= sl:
                    closed = True
                    exit_price = sl
                    exit_reason = 'STOP_LOSS (損切り)'
                elif low <= tp:
                    closed = True
                    exit_price = tp
                    exit_reason = 'TAKE_PROFIT (利確)'

            if closed:
                diff = (exit_price - entry_p) if pos_type == 'BUY' else (entry_p - exit_price)
                pnl_jpy = diff * units if is_jpy_quote else (diff * units * 150.0)

                balance += pnl_jpy
                active_position['exit_time'] = bar_time
                active_position['exit_price'] = exit_price
                active_position['pnl_jpy'] = round(pnl_jpy, 1)
                active_position['exit_reason'] = exit_reason
                trades.append(active_position)
                active_position = None

        equity_curve.append({'time': bar_time, 'balance': round(balance, 1)})

        # Entry signal check on closed bar
        if active_position is None:
            c_price = float(current_bar['Close'])
            ema_20 = float(current_bar['ema_20'])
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

            # 1. ADX Trend Strength Filter (Avoid choppy range markets)
            has_trend_strength = (adx >= 20.0)

            # 2. MACD Signals
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)

            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

            # 3. Trend Alignment
            is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
            is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            # BUY ENTRY
            if has_trend_strength and is_bull_trend and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price - sl_dist
                tp = price + tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist if is_jpy_quote else (sl_dist * 150.0)
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                margin = (units * price) / 25.0 if is_jpy_quote else (units * price * 150.0) / 25.0

                active_position = {
                    'symbol': pair_symbol,
                    'type': 'BUY',
                    'entry_time': bar_time,
                    'entry_price': price,
                    'sl': round(sl, 4 if pair_symbol == 'EUR/USD' else 3),
                    'tp': round(tp, 4 if pair_symbol == 'EUR/USD' else 3),
                    'units': units,
                    'margin': round(margin, 1)
                }

            # SELL ENTRY
            elif has_trend_strength and is_bear_trend and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price + sl_dist
                tp = price - tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist if is_jpy_quote else (sl_dist * 150.0)
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                margin = (units * price) / 25.0 if is_jpy_quote else (units * price * 150.0) / 25.0

                active_position = {
                    'symbol': pair_symbol,
                    'type': 'SELL',
                    'entry_time': bar_time,
                    'entry_price': price,
                    'sl': round(sl, 4 if pair_symbol == 'EUR/USD' else 3),
                    'tp': round(tp, 4 if pair_symbol == 'EUR/USD' else 3),
                    'units': units,
                    'margin': round(margin, 1)
                }

    total_trades = len(trades)
    winning_trades = [t for t in trades if t['pnl_jpy'] > 0]
    losing_trades = [t for t in trades if t['pnl_jpy'] < 0]

    win_count = len(winning_trades)
    loss_count = len(losing_trades)
    win_rate = round((win_count / total_trades * 100), 1) if total_trades > 0 else 0.0

    total_profit = sum(t['pnl_jpy'] for t in winning_trades)
    total_loss = abs(sum(t['pnl_jpy'] for t in losing_trades))
    profit_factor = round(total_profit / total_loss, 2) if total_loss > 0 else (999.0 if total_profit > 0 else 0.0)

    net_pnl = balance - initial_balance
    return {
        'symbol': pair_symbol,
        'net_pnl': round(net_pnl, 1),
        'roi_pct': round((net_pnl / initial_balance) * 100, 2),
        'total_trades': total_trades,
        'win_count': win_count,
        'loss_count': loss_count,
        'win_rate': win_rate,
        'profit_factor': profit_factor,
        'trades': trades
    }

if __name__ == '__main__':
    for lookback in [400, 700]:
        print(f"\n=================== OPTIMIZED LOOKBACK: {lookback} BARS ===================")
        tot_pnl = 0.0
        tot_wins = 0
        tot_trades = 0
        for sym in SUPPORTED_PAIRS:
            res = run_optimized_backtest(sym, '1h', 100000.0, 1.5, lookback)
            tot_pnl += res['net_pnl']
            tot_wins += res['win_count']
            tot_trades += res['total_trades']
            print(f"{sym:8}: PnL = {res['net_pnl']:+8.1f} JPY | {res['total_trades']:2d}戦{res['win_count']:2d}勝{res['loss_count']:2d}敗 (勝率 {res['win_rate']:5.1f}%) | PF = {res['profit_factor']:4.2f}")
        total_wr = round(tot_wins / tot_trades * 100, 1) if tot_trades > 0 else 0.0
        print(f"--> 全銘柄合算純損益: {tot_pnl:+8.1f} JPY (通算勝率 {total_wr}%, 全{tot_trades}戦)")
