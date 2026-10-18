import sys
import os
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from trading_engine import fetch_pair_data, compute_indicators, SUPPORTED_PAIRS

sys.stdout.reconfigure(encoding='utf-8')

def evaluate_all(lookback=1000, low_t=30.0, high_t=70.0):
    total_net_pnl_base = 0
    total_net_pnl_filt = 0
    total_trades_base = 0
    total_trades_filt = 0
    total_wins_base = 0
    total_wins_filt = 0

    print(f"\n=======================================================")
    print(f"  MULTI-PAIR EVALUATION (Lookback={lookback}, 4H RSI Bounds: {low_t} - {high_t})")
    print(f"=======================================================")

    for pair_symbol in ['EUR/USD', 'GBP/USD', 'CAD/JPY', 'AUD/JPY']:
        df_1h = fetch_pair_data(pair_symbol, timeframe='1h', limit=lookback)
        df_1h = compute_indicators(df_1h)
        df_4h = fetch_pair_data(pair_symbol, timeframe='4h', limit=lookback // 4 + 50)
        df_4h = compute_indicators(df_4h)

        df_4h_closed = df_4h[['rsi']].copy()
        df_4h_closed['closed_at'] = df_4h.index + pd.Timedelta(hours=4)
        df_4h_closed['closed_at'] = df_4h_closed['closed_at'].astype(df_1h.index.dtype)
        df_4h_closed = df_4h_closed.rename(columns={'rsi': 'rsi_4h'})
        df_4h_closed = df_4h_closed.sort_values('closed_at')

        df_1h_sorted = df_1h.sort_index()
        merged = pd.merge_asof(df_1h_sorted, df_4h_closed, left_index=True, right_on='closed_at', direction='backward')
        merged.index = df_1h_sorted.index
        df = merged

        pair_info = SUPPORTED_PAIRS[pair_symbol]
        pip_val = pair_info['pip_value']
        quote_curr = pair_info.get('quote_currency', 'USD')
        pip_conv = 1.0 if quote_curr == 'JPY' else 150.0

        for use_filter in [False, True]:
            balance = 100000.0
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

                    target_adx = pair_info.get('adx_threshold', 20.0)
                    sl_mult = pair_info.get('sl_multiplier', 1.5)
                    min_pips = pair_info.get('min_pips', 15)

                    has_trend_strength = (adx >= target_adx)
                    macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
                    macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)

                    is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01) and (ema_20 >= ema_50)
                    is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01) and (ema_20 <= ema_50)

                    pass_buy = (rsi_4h < high_t) if use_filter else True
                    pass_sell = (rsi_4h > low_t) if use_filter else True

                    if has_trend_strength and is_bull_trend and macd_cross_up and (40 <= rsi <= 62) and pass_buy:
                        sl_dist = max(atr * sl_mult, min_pips * pip_val)
                        tp_dist = sl_dist * 1.5
                        sl = price - sl_dist
                        tp = price + tp_dist
                        max_loss = balance * (1.5 / 100.0)
                        loss_per_u = sl_dist * pip_conv
                        units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                        active_position = {'type': 'BUY', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

                    elif has_trend_strength and is_bear_trend and macd_cross_down and (38 <= rsi <= 60) and pass_sell:
                        sl_dist = max(atr * sl_mult, min_pips * pip_val)
                        tp_dist = sl_dist * 1.5
                        sl = price + sl_dist
                        tp = price - tp_dist
                        max_loss = balance * (1.5 / 100.0)
                        loss_per_u = sl_dist * pip_conv
                        units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                        active_position = {'type': 'SELL', 'entry_time': bar_time, 'entry_price': price, 'sl': sl, 'tp': tp, 'units': units}

            wins = [t for t in trades if t['pnl_jpy'] > 0]
            losses = [t for t in trades if t['pnl_jpy'] < 0]
            win_rate = round(len(wins) / len(trades) * 100, 1) if trades else 0.0
            tot_prof = sum(t['pnl_jpy'] for t in wins)
            tot_loss = abs(sum(t['pnl_jpy'] for t in losses))
            pf = round(tot_prof / tot_loss, 2) if tot_loss > 0 else (999.0 if tot_prof > 0 else 0.0)
            net_pnl = balance - 100000.0

            status_str = "WITH 4H RSI" if use_filter else "BASELINE   "
            print(f"[{pair_symbol}] {status_str}: Trades={len(trades):2d}, WinRate={win_rate:5.1f}%, NetPnL={net_pnl:+7,.0f}円, PF={pf}")

            if not use_filter:
                total_net_pnl_base += net_pnl
                total_trades_base += len(trades)
                total_wins_base += len(wins)
            else:
                total_net_pnl_filt += net_pnl
                total_trades_filt += len(trades)
                total_wins_filt += len(wins)

    wr_base = (total_wins_base / total_trades_base * 100) if total_trades_base else 0
    wr_filt = (total_wins_filt / total_trades_filt * 100) if total_trades_filt else 0
    print(f"\n--- OVERALL TOTALS ---")
    print(f"Baseline   : Trades={total_trades_base}, Overall WinRate={wr_base:.1f}%, Total Net PnL={total_net_pnl_base:+,.0f}円")
    print(f"WITH 4H RSI: Trades={total_trades_filt}, Overall WinRate={wr_filt:.1f}%, Total Net PnL={total_net_pnl_filt:+,.0f}円")

evaluate_all(lookback=1000, low_t=30.0, high_t=70.0)
