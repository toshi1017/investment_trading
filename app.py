"""
Flask Web Application for FX Trading Assistant & Paper Trading
"""

import sys
import traceback
from datetime import datetime

# Prevent UnicodeEncodeError on Windows console & ensure immediate flushing
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
        sys.stderr.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except Exception:
        pass

import pandas as pd
from flask import Flask, render_template, jsonify, request
from trading_engine import (
    SUPPORTED_PAIRS,
    fetch_pair_data,
    compute_indicators,
    analyze_low_risk_signal,
    run_backtest
)
from paper_portfolio import PaperPortfolio
from notifier import NotificationManager
from background_scanner import BackgroundScanner

import os

app = Flask(__name__)
app.debug = True  # Explicitly enable debug so reloader parent process does not launch scanner
portfolio = PaperPortfolio()
notifier = NotificationManager()
scanner = BackgroundScanner(notifier)

# Ensure background scanner thread starts EXACTLY ONCE (only in reloader worker or non-debug mode)
if os.environ.get('WERKZEUG_RUN_MAIN') == 'true' or not app.debug:
    scanner.start()

@app.route('/')
def index():
    return render_template('index.html', pairs=SUPPORTED_PAIRS)

@app.route('/api/pairs', methods=['GET'])
def get_pairs():
    pairs_list = []
    forex_list = []
    crypto_list = []
    cfd_list = []

    for sym, info in SUPPORTED_PAIRS.items():
        item = {
            'symbol': sym,
            'name': info['name'],
            'quote': info['quote_currency'],
            'asset_type': info.get('asset_type', 'forex'),
            'unit_name': info.get('unit_name', '通貨'),
            'decimals': info.get('decimals', 5),
            'icon': info.get('icon', '')
        }
        pairs_list.append(item)
        if info.get('asset_type') == 'crypto':
            crypto_list.append(sym)
        elif info.get('asset_type') == 'cfd':
            cfd_list.append(sym)
        else:
            forex_list.append(sym)

    return jsonify({
        'status': 'success',
        'pairs': pairs_list,
        'forex': forex_list,
        'crypto': crypto_list,
        'cfd': cfd_list
    })

@app.route('/api/market-summary', methods=['GET'])
def get_market_summary():
    """
    Fetch quick rates and signals for supported pairs (filtered by category if requested)
    """
    category = request.args.get('category', 'all')  # 'all', 'forex', 'crypto', 'cfd'
    summary = []
    current_prices = {}

    target_pairs = {
        sym: info for sym, info in SUPPORTED_PAIRS.items()
        if category == 'all' or info.get('asset_type', 'forex') == category
    }

    for symbol, info in target_pairs.items():
        try:
            df = fetch_pair_data(symbol, timeframe='1h', limit=70)
            df = compute_indicators(df)
            sig = analyze_low_risk_signal(df, symbol, account_balance=portfolio.balance)
            
            cur_price = float(df['Close'].iloc[-1])
            prev_price = float(df['Close'].iloc[-2]) if len(df) > 1 else cur_price
            change_pips = (cur_price - prev_price) / info['pip_value']
            change_pct = ((cur_price - prev_price) / prev_price) * 100 if prev_price > 0 else 0.0

            current_prices[symbol] = cur_price
            decimals = info.get('decimals', 4 if symbol == 'EUR/USD' else 3)

            summary.append({
                'symbol': symbol,
                'name': info['name'],
                'asset_type': info.get('asset_type', 'forex'),
                'icon': info.get('icon', ''),
                'price': round(cur_price, decimals),
                'change_pips': round(change_pips, 1),
                'change_pct': round(change_pct, 2),
                'action': sig.get('action', 'NEUTRAL'),
                'action_jp': sig.get('action_jp', '様子見'),
                'confidence': sig.get('confidence', 0),
                'rsi': sig.get('indicators', {}).get('rsi', 50),
                'macd_status': sig.get('indicators', {}).get('macd_status', '中立'),
                'trade_plan': sig.get('trade_plan', {}),
                'reasons': sig.get('reasons', [])
            })
        except Exception as e:
            print(f"Error fetching summary for {symbol}: {e}")
            summary.append({
                'symbol': symbol,
                'name': info['name'],
                'asset_type': info.get('asset_type', 'forex'),
                'icon': info.get('icon', ''),
                'price': 0.0,
                'change_pips': 0.0,
                'change_pct': 0.0,
                'action': 'NEUTRAL',
                'action_jp': '取得中',
                'confidence': 0,
                'rsi': 50,
                'trade_plan': {},
                'reasons': []
            })

    # Update open positions with these latest prices
    portfolio_status = portfolio.update_positions_with_market_prices(current_prices)

    # Trigger notifications for auto-closed positions (SL / TP)
    if portfolio_status.get('auto_closed'):
        for closed_item in portfolio_status['auto_closed']:
            try:
                notifier.notify_trade_closed(closed_item)
            except Exception as e:
                print(f"Error sending trade closed notification: {e}")

    return jsonify({
        'status': 'success',
        'category': category,
        'summary': summary,
        'portfolio': portfolio_status
    })

@app.route('/api/ohlcv', methods=['GET'])
def get_ohlcv():
    """
    Return candlestick data formatted for Lightweight Charts, plus indicators
    """
    symbol = request.args.get('symbol', 'USD/JPY')
    timeframe = request.args.get('timeframe', '1h')
    limit = int(request.args.get('limit', 200))

    if symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': f'Invalid symbol {symbol}'}), 400

    try:
        df = fetch_pair_data(symbol, timeframe=timeframe, limit=max(limit, 200))
        df = compute_indicators(df)
        if len(df) > limit:
            df = df.iloc[-limit:]

        candles = []
        ema20_series = []
        ema50_series = []
        ema200_series = []
        macd_series = []
        macd_signal_series = []
        macd_hist_series = []
        rsi_series = []
        bb_upper_series = []
        bb_lower_series = []

        is_daily = (timeframe == '1d')

        for idx, row in df.iterrows():
            # Format time for TradingView Lightweight charts
            # For intraday: unix timestamp in seconds
            # For daily: string 'YYYY-MM-DD'
            if is_daily:
                t_val = idx.strftime('%Y-%m-%d')
            else:
                t_val = int(idx.timestamp())

            o = float(row['Open'])
            h = float(row['High'])
            l = float(row['Low'])
            c = float(row['Close'])

            candles.append({
                'time': t_val,
                'open': o,
                'high': h,
                'low': l,
                'close': c
            })

            if not pd.isna(row['ema_20']):
                ema20_series.append({'time': t_val, 'value': float(row['ema_20'])})
            if not pd.isna(row['ema_50']):
                ema50_series.append({'time': t_val, 'value': float(row['ema_50'])})
            if not pd.isna(row['ema_200']):
                ema200_series.append({'time': t_val, 'value': float(row['ema_200'])})

            if not pd.isna(row['bb_upper']):
                bb_upper_series.append({'time': t_val, 'value': float(row['bb_upper'])})
            if not pd.isna(row['bb_lower']):
                bb_lower_series.append({'time': t_val, 'value': float(row['bb_lower'])})

            if not pd.isna(row['macd_line']) and not pd.isna(row['macd_signal']):
                macd_series.append({'time': t_val, 'value': float(row['macd_line'])})
                macd_signal_series.append({'time': t_val, 'value': float(row['macd_signal'])})
                hist_val = float(row['macd_hist'])
                macd_hist_series.append({
                    'time': t_val,
                    'value': hist_val,
                    'color': '#10b981' if hist_val >= 0 else '#ef4444'
                })

            if not pd.isna(row['rsi']):
                rsi_series.append({'time': t_val, 'value': float(row['rsi'])})

        return jsonify({
            'status': 'success',
            'symbol': symbol,
            'timeframe': timeframe,
            'candles': candles,
            'ema20': ema20_series,
            'ema50': ema50_series,
            'ema200': ema200_series,
            'bb_upper': bb_upper_series,
            'bb_lower': bb_lower_series,
            'macd': macd_series,
            'macd_signal': macd_signal_series,
            'macd_hist': macd_hist_series,
            'rsi': rsi_series
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/signal', methods=['GET'])
def get_signal():
    """
    Get detailed signal and lot recommendations
    """
    symbol = request.args.get('symbol', 'USD/JPY')
    timeframe = request.args.get('timeframe', '1h')
    risk_pct = float(request.args.get('risk_pct', 1.5))

    if symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': f'Invalid symbol {symbol}'}), 400

    try:
        df = fetch_pair_data(symbol, timeframe=timeframe, limit=200)
        df = compute_indicators(df)
        sig = analyze_low_risk_signal(
            df,
            symbol,
            account_balance=portfolio.balance,
            risk_pct=risk_pct
        )
        return jsonify({'status': 'success', 'data': sig})
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/backtest', methods=['POST'])
def run_backtest_endpoint():
    """
    Execute backtest
    """
    data = request.json or {}
    symbol = data.get('symbol', 'USD/JPY')
    timeframe = data.get('timeframe', '1h')
    risk_pct = float(data.get('risk_pct', 1.5))
    initial_balance = float(data.get('initial_balance', 100000.0))
    lookback = int(data.get('lookback', 350))

    adx_param = data.get('adx_threshold')
    if adx_param is not None and str(adx_param).lower() != 'auto':
        try:
            adx_threshold = float(adx_param)
        except (ValueError, TypeError):
            adx_threshold = None
    else:
        adx_threshold = None

    valid_all_symbols = ['ALL', 'ALL_FOREX', 'ALL_CRYPTO', 'ALL_CFD']
    if symbol not in valid_all_symbols and symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': f'Invalid symbol {symbol}'}), 400

    try:
        if symbol in valid_all_symbols:
            if symbol == 'ALL_FOREX':
                target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'forex']
                label = 'ALL_FOREX (FX高勝率厳選4銘柄合算)'
            elif symbol == 'ALL_CRYPTO':
                target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'crypto']
                label = 'ALL_CRYPTO (暗号資産全4銘柄合算)'
            elif symbol == 'ALL_CFD':
                target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'cfd']
                label = 'ALL_CFD (CFD厳選5銘柄合算)'
            else:
                target_syms = list(SUPPORTED_PAIRS.keys())
                label = 'ALL (全13銘柄合算)'

            pair_breakdown = {}
            total_pnl = 0.0
            total_trades = 0
            total_wins = 0
            total_losses = 0
            total_profit = 0.0
            total_loss = 0.0
            all_trades = []

            max_dds = []
            for sym in target_syms:
                res = run_backtest(
                    sym,
                    timeframe=timeframe,
                    initial_balance=initial_balance,
                    risk_pct=risk_pct,
                    lookback=lookback,
                    adx_threshold=adx_threshold
                )
                pair_breakdown[sym] = {
                    'net_pnl': res['net_pnl'],
                    'roi_pct': res['roi_pct'],
                    'total_trades': res['total_trades'],
                    'win_count': res['win_count'],
                    'loss_count': res['loss_count'],
                    'win_rate': res['win_rate'],
                    'profit_factor': res['profit_factor']
                }
                total_pnl += res['net_pnl']
                total_trades += res['total_trades']
                total_wins += res['win_count']
                total_losses += res['loss_count']
                total_profit += res.get('total_profit', 0.0)
                total_loss += res.get('total_loss', 0.0)
                max_dds.append(res.get('max_drawdown_pct', 0.0))
                all_trades.extend(res['trades'])

            all_trades.sort(key=lambda t: t['entry_time'], reverse=True)
            overall_wr = round((total_wins / total_trades * 100), 1) if total_trades > 0 else 0.0
            overall_pf = round(total_profit / total_loss, 2) if total_loss > 0 else (999.0 if total_profit > 0 else 0.0)
            max_dd = max(max_dds) if max_dds else 0.0

            combined = {
                'is_all': True,
                'symbol': label,
                'timeframe': timeframe,
                'initial_balance': initial_balance,
                'final_balance': round(initial_balance + total_pnl, 1),
                'net_pnl': round(total_pnl, 1),
                'roi_pct': round((total_pnl / initial_balance) * 100, 2),
                'total_trades': total_trades,
                'win_count': total_wins,
                'loss_count': total_losses,
                'win_rate': overall_wr,
                'profit_factor': overall_pf,
                'max_drawdown_pct': round(max_dd, 1),
                'pair_breakdown': pair_breakdown,
                'trades': all_trades[:25] # Recent 25 trades
            }
            return jsonify({'status': 'success', 'data': combined})

        results = run_backtest(
            symbol,
            timeframe=timeframe,
            initial_balance=initial_balance,
            risk_pct=risk_pct,
            lookback=lookback,
            adx_threshold=adx_threshold
        )
        return jsonify({'status': 'success', 'data': results})
    except Exception as e:
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/portfolio', methods=['GET'])
def get_portfolio():
    """
    Get current portfolio status
    """
    # Fetch latest prices for open positions
    current_prices = {}
    for pos in portfolio.positions:
        sym = pos['symbol']
        if sym not in current_prices:
            try:
                df = fetch_pair_data(sym, timeframe='1h', limit=5)
                current_prices[sym] = float(df['Close'].iloc[-1])
            except Exception:
                current_prices[sym] = pos['entry_price']

    data = portfolio.update_positions_with_market_prices(current_prices)
    return jsonify({'status': 'success', 'data': data})

@app.route('/api/portfolio/order', methods=['POST'])
def place_order():
    """
    Place a paper trading order
    """
    data = request.json or {}
    symbol = data.get('symbol')
    side = data.get('side', 'BUY').upper()
    entry_price = float(data.get('entry_price', 0))
    units = float(data.get('units', 1000))
    sl = float(data.get('stop_loss', 0))
    tp = float(data.get('take_profit', 0))
    note = data.get('note', 'シグナル発注')

    if symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': 'Invalid symbol'}), 400

    if entry_price <= 0:
        # fetch latest price
        try:
            df = fetch_pair_data(symbol, timeframe='1h', limit=5)
            entry_price = float(df['Close'].iloc[-1])
        except Exception as e:
            return jsonify({'status': 'error', 'message': f'Failed to get price: {e}'}), 500

    res = portfolio.open_position(
        symbol=symbol,
        side=side,
        entry_price=entry_price,
        units=units,
        sl=sl,
        tp=tp,
        note=note
    )

    if 'error' in res:
        return jsonify({'status': 'error', 'message': res['error']}), 400

    return jsonify({'status': 'success', 'position': res['position']})

@app.route('/api/portfolio/close', methods=['POST'])
def close_order():
    """
    Close an active paper trade
    """
    data = request.json or {}
    pos_id = data.get('pos_id')
    exit_price = data.get('exit_price')

    pos = next((p for p in portfolio.positions if p['id'] == pos_id), None)
    if not pos:
        return jsonify({'status': 'error', 'message': 'Position not found'}), 404

    if exit_price is None or float(exit_price) <= 0:
        try:
            df = fetch_pair_data(pos['symbol'], timeframe='1h', limit=5)
            exit_price = float(df['Close'].iloc[-1])
        except Exception:
            exit_price = pos['entry_price']
    else:
        exit_price = float(exit_price)

    res = portfolio.close_position(pos_id, exit_price, reason='手動決済')
    return jsonify(res)

@app.route('/api/portfolio/reset', methods=['POST'])
def reset_portfolio():
    """
    Reset portfolio balance
    """
    data = request.json or {}
    balance = float(data.get('balance', 100000.0))
    res = portfolio.reset_account(balance=balance)
    return jsonify(res)

@app.route('/api/notifications/config', methods=['GET', 'POST'])
def handle_notification_config():
    """
    Get or update notification settings
    """
    if request.method == 'POST':
        data = request.json or {}
        res = notifier.save_config(data)
        # Update scanner interval if changed
        if 'check_interval_minutes' in data:
            scanner.interval_minutes = int(data['check_interval_minutes'])
        return jsonify(res)
    else:
        # Mask sensitive token slightly for security if present
        cfg = notifier.config.copy()
        return jsonify({'status': 'success', 'config': cfg})

@app.route('/api/notifications/test', methods=['POST'])
def test_notification():
    """
    Send a test notification
    """
    data = request.json or {}
    # Temporarily apply submitted test settings if provided
    if data:
        channel = data.get('channel', notifier.config.get('channel', 'line_bot'))
        if channel == 'line_bot':
            token = data.get('line_bot_token', notifier.config.get('line_bot_token'))
            uid = data.get('line_bot_user_id', notifier.config.get('line_bot_user_id'))
            test_msg = f"🔔【FX SMART SHIELD】\nLINE通知のテスト送信に成功しました！\n低リスクシグナル検知時にこの通知が届きます。\n日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            
            # Temporary override for test
            orig_token = notifier.config.get('line_bot_token')
            orig_uid = notifier.config.get('line_bot_user_id')
            notifier.config['line_bot_token'] = token
            notifier.config['line_bot_user_id'] = uid
            res = notifier.send_line_messaging_api(test_msg)
            notifier.config['line_bot_token'] = orig_token
            notifier.config['line_bot_user_id'] = orig_uid
            return jsonify(res)
        elif channel == 'discord':
            webhook = data.get('discord_webhook_url', notifier.config.get('discord_webhook_url'))
            test_msg = f"🔔 **【FX SMART SHIELD】**\nDiscord通知のテスト送信に成功しました！\n低リスクシグナル検知時にこの通知が届きます。\n日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            
            orig_webhook = notifier.config.get('discord_webhook_url')
            notifier.config['discord_webhook_url'] = webhook
            res = notifier.send_discord(test_msg)
            notifier.config['discord_webhook_url'] = orig_webhook
            return jsonify(res)
        elif channel == 'line_notify':
            token = data.get('line_notify_token', notifier.config.get('line_notify_token'))
            test_msg = f"\n🔔【FX SMART SHIELD】\nLINE Notifyテスト送信に成功しました！\n日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            orig_token = notifier.config.get('line_notify_token')
            notifier.config['line_notify_token'] = token
            res = notifier.send_line_notify(test_msg)
            notifier.config['line_notify_token'] = orig_token
            return jsonify(res)

    test_msg = f"🔔【FX SMART SHIELD】\n通知のテスト送信に成功しました！\n日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    res = notifier.send_text(test_msg)
    return jsonify(res)

if __name__ == '__main__':
    print("Starting FX Trading Assistant Server on http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)
