"""
Flask Web Application for FX Trading Assistant & Paper Trading
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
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
from settings import APP_DEBUG, APP_HOST, APP_PORT, get_logger
from trading_engine import (
    SUPPORTED_PAIRS,
    fetch_pair_data,
    compute_indicators,
    analyze_low_risk_signal,
    get_signal_data,
    run_backtest
)
from paper_portfolio import PaperPortfolio
from notifier import NotificationManager
from background_scanner import BackgroundScanner

logger = get_logger('app')

DEFAULT_SYMBOL = next(iter(SUPPORTED_PAIRS))
VALID_TIMEFRAMES = ('15m', '1h', '4h', '1d')

app = Flask(__name__)
# Debug is OFF by default (the Werkzeug debugger allows remote code execution). Enable only via APP_DEBUG=true.
app.debug = APP_DEBUG
portfolio = PaperPortfolio()
notifier = NotificationManager()
scanner = BackgroundScanner(notifier, portfolio=portfolio)

# Ensure background scanner thread starts EXACTLY ONCE (only in reloader worker or non-debug mode)
if os.environ.get('WERKZEUG_RUN_MAIN') == 'true' or not app.debug:
    scanner.start()


def _timeframe_arg(value: str) -> str:
    return value if value in VALID_TIMEFRAMES else '1h'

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

    def build_item(symbol, info):
        try:
            df = get_signal_data(symbol, timeframe='1h')
            sig = analyze_low_risk_signal(df, symbol, account_balance=portfolio.balance)

            cur_price = float(df['Close'].iloc[-1])
            prev_price = float(df['Close'].iloc[-2]) if len(df) > 1 else cur_price
            change_pips = (cur_price - prev_price) / info['pip_value']
            change_pct = ((cur_price - prev_price) / prev_price) * 100 if prev_price > 0 else 0.0

            decimals = info.get('decimals', 3)

            return cur_price, {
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
            }
        except Exception as e:
            logger.warning("Error fetching summary for %s: %s", symbol, e)
            return None, {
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
            }

    # Fetch all symbols in parallel (data cache is thread-safe)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda kv: (kv[0], build_item(*kv)), target_pairs.items()))
    for symbol, (cur_price, item) in results:
        summary.append(item)
        if cur_price is not None:
            current_prices[symbol] = cur_price

    # Update open positions with these latest prices
    portfolio_status = portfolio.update_positions_with_market_prices(current_prices)

    # Trigger notifications for auto-closed positions (SL / TP)
    if portfolio_status.get('auto_closed'):
        for closed_item in portfolio_status['auto_closed']:
            try:
                notifier.notify_trade_closed(closed_item)
            except Exception as e:
                logger.warning("Error sending trade closed notification: %s", e)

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
    symbol = request.args.get('symbol', DEFAULT_SYMBOL)
    timeframe = _timeframe_arg(request.args.get('timeframe', '1h'))
    limit = max(20, min(int(request.args.get('limit', 200)), 2000))

    if symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': f'Invalid symbol {symbol}'}), 400

    try:
        # Fetch extra warmup bars so EMA200 etc. are valid for the displayed window
        df = fetch_pair_data(symbol, timeframe=timeframe, limit=limit + 300)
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
        logger.exception("ohlcv failed")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/signal', methods=['GET'])
def get_signal():
    """
    Get detailed signal and lot recommendations
    """
    symbol = request.args.get('symbol', DEFAULT_SYMBOL)
    timeframe = _timeframe_arg(request.args.get('timeframe', '1h'))
    risk_pct = max(0.1, min(float(request.args.get('risk_pct', 1.5)), 10.0))

    if symbol not in SUPPORTED_PAIRS:
        return jsonify({'status': 'error', 'message': f'Invalid symbol {symbol}'}), 400

    try:
        # Same data preparation as the background scanner -> dashboard and LINE always agree
        df = get_signal_data(symbol, timeframe=timeframe)
        sig = analyze_low_risk_signal(
            df,
            symbol,
            account_balance=portfolio.balance,
            risk_pct=risk_pct,
            timeframe=timeframe
        )
        return jsonify({'status': 'success', 'data': sig})
    except Exception as e:
        logger.exception("signal failed")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/backtest', methods=['POST'])
def run_backtest_endpoint():
    """
    Execute backtest
    """
    data = request.json or {}
    symbol = data.get('symbol', DEFAULT_SYMBOL)
    timeframe = _timeframe_arg(data.get('timeframe', '1h'))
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
                label = f'ALL_FOREX (FX厳選{len(target_syms)}銘柄合算)'
            elif symbol == 'ALL_CRYPTO':
                target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'crypto']
                label = f'ALL_CRYPTO (暗号資産全{len(target_syms)}銘柄合算)'
            elif symbol == 'ALL_CFD':
                target_syms = [s for s, i in SUPPORTED_PAIRS.items() if i.get('asset_type') == 'cfd']
                label = f'ALL_CFD (CFD厳選{len(target_syms)}銘柄合算)'
            else:
                target_syms = list(SUPPORTED_PAIRS.keys())
                label = f'ALL (全{len(target_syms)}銘柄合算)'

            pair_breakdown = {}
            total_pnl = 0.0
            total_trades = 0
            total_wins = 0
            total_losses = 0
            total_profit = 0.0
            total_loss = 0.0
            all_trades = []
            max_dds = []

            def _run_single(sym):
                return sym, run_backtest(
                    sym,
                    timeframe=timeframe,
                    initial_balance=initial_balance,
                    risk_pct=risk_pct,
                    lookback=lookback,
                    adx_threshold=adx_threshold
                )

            max_workers = min(len(target_syms), 6)
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                results_map = dict(executor.map(_run_single, target_syms))

            for sym in target_syms:
                res = results_map[sym]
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
        logger.exception("backtest failed")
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
        # Secrets are masked (****abcd); sending a masked value back keeps the stored secret unchanged
        return jsonify({'status': 'success', 'config': notifier.get_public_config()})

@app.route('/api/notifications/test', methods=['POST'])
def test_notification():
    """
    Send a test notification
    """
    data = request.json or {}
    now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    # Submitted values are used only for this request (shared config is never mutated);
    # masked/empty values fall back to the stored secret.
    if data:
        channel = data.get('channel', notifier.config.get('channel', 'line_bot'))
        if channel == 'line_bot':
            test_msg = f"🔔【FX SMART SHIELD】\nLINE通知のテスト送信に成功しました！\n低リスクシグナル検知時にこの通知が届きます。\n日時: {now_str}"
            return jsonify(notifier.send_line_messaging_api(
                test_msg,
                token=notifier.resolve_override('line_bot_token', data.get('line_bot_token')),
                user_id=notifier.resolve_override('line_bot_user_id', data.get('line_bot_user_id'))))
        elif channel == 'discord':
            test_msg = f"🔔 **【FX SMART SHIELD】**\nDiscord通知のテスト送信に成功しました！\n低リスクシグナル検知時にこの通知が届きます。\n日時: {now_str}"
            return jsonify(notifier.send_discord(
                test_msg, webhook_url=notifier.resolve_override('discord_webhook_url', data.get('discord_webhook_url'))))
        elif channel == 'line_notify':
            test_msg = f"\n🔔【FX SMART SHIELD】\nLINE Notifyテスト送信に成功しました！\n日時: {now_str}"
            return jsonify(notifier.send_line_notify(
                test_msg, token=notifier.resolve_override('line_notify_token', data.get('line_notify_token'))))

    test_msg = f"🔔【FX SMART SHIELD】\n通知のテスト送信に成功しました！\n日時: {now_str}"
    return jsonify(notifier.send_text(test_msg))

APP_LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.app.lock')

def _acquire_app_lock():
    try:
        f = open(APP_LOCK_FILE, 'a+')
        if os.name == 'nt':
            import msvcrt
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except (OSError, IOError):
                logger.error("別のSMART SHIELDインスタンスが既に起動しています。多重起動を防止するため終了します。")
                print("【エラー】別のSMART SHIELDインスタンスが既に起動しています。多重起動を防止するため終了します。", file=sys.stderr)
                sys.exit(1)
        return f
    except Exception as e:
        logger.warning("App lock check warning: %s", e)
        return None

if __name__ == '__main__':
    _lock_handle = _acquire_app_lock()
    url = f"http://{'localhost' if APP_HOST in ('127.0.0.1', '0.0.0.0') else APP_HOST}:{APP_PORT}"
    if APP_DEBUG:
        logger.warning("DEBUG mode is ON. Do not expose this server to other devices.")
        app.run(host=APP_HOST, port=APP_PORT, debug=True)
    else:
        try:
            from waitress import serve
            logger.info("Starting SMART SHIELD (waitress) on %s", url)
            serve(app, host=APP_HOST, port=APP_PORT, threads=8)
        except ImportError:
            logger.info("Starting SMART SHIELD (Flask) on %s", url)
            app.run(host=APP_HOST, port=APP_PORT, debug=False, threaded=True)
