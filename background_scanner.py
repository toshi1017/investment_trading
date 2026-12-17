"""
Background Market Scanner & Auto-Notification Worker
Runs in a background thread and checks low-risk signals for all supported pairs.

Scheduling
- Each symbol is re-evaluated shortly after its 1h bar closes (bar close + data delay + grace),
  with a fallback scan every `check_interval_minutes`.

State-Transition based notifications:
- Notifies EXACTLY ONCE when transitioning from '様子見 (NEUTRAL)' to '買い (BUY)' or '売り (SELL)',
  or on a direct reversal ('BUY' to 'SELL' / 'SELL' to 'BUY').
- NEVER repeats notifications while remaining in the same signal state.
- State is only committed after a SUCCESSFUL send; failed sends are retried while the signal bar is current.
- Re-arms for the next notification only after returning to 'NEUTRAL'.
- State is persisted to scanner_state.json across server reboots.

Also
- Paper-trading SL/TP is checked with bar High/Low on every scan (works without the browser).
- Data-feed failure / recovery alerts and an optional daily heartbeat are sent.
"""

import json
import os
import sys
import threading
import time
from datetime import datetime

import pandas as pd

# Prevent UnicodeEncodeError on Windows cp932 consoles
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from settings import atomic_write_json, get_logger
from trading_engine import (JST, SUPPORTED_PAIRS, _bar_time_jst, _to_utc_timestamp,
                            analyze_low_risk_signal, evaluate_position_exit_signal,
                            get_closed_bar_index, get_jpy_rate, get_signal_data)
from notifier import NotificationManager

logger = get_logger('scanner')

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scanner_state.json')
SCANNER_LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.scanner.lock')

TICK_SECONDS = 30            # main loop resolution
BAR_CLOSE_GRACE_SEC = 90     # wait after bar close before scanning (data propagation)
NEW_BAR_RETRY_SEC = 60       # retry interval while waiting for the new bar to appear
NEW_BAR_MAX_ATTEMPTS = 5
MAX_SEND_RETRIES = 5
FAILURE_ALERT_THRESHOLD = 3  # consecutive failed scans before a system alert

DEFAULT_PAIR_STATE = {
    'direction': 'NEUTRAL',
    'last_action': 'NEUTRAL',
    'last_notified_bar': None,
    'last_notified_time': 0,
    'last_plan': None,
    'notified_exit_type': None
}


class BackgroundScanner:
    def __init__(self, notifier: NotificationManager, interval_minutes: int = 5, portfolio=None):
        self.notifier = notifier
        self.portfolio = portfolio
        self.interval_minutes = interval_minutes
        self.is_running = False
        self.thread = None
        self.state_file = STATE_FILE
        self._lock = threading.Lock()
        self.pair_states = self._load_states()
        # In-memory scheduling / retry bookkeeping
        self._last_attempt = {}      # symbol -> ts of last scan
        self._last_bar_start = {}    # symbol -> pd.Timestamp of last evaluated closed bar
        self._new_bar_attempts = {}  # symbol -> attempts while waiting for the next bar
        self._pending = {}           # symbol -> {'sig': dict, 'attempts': int}
        self._fail_counts = {}       # symbol -> consecutive failures
        self._alerted = set()        # symbols currently in alert state
        self._last_heartbeat_date = None

    # ------------------------------------------------------------------
    # State persistence
    # ------------------------------------------------------------------
    def _load_states(self) -> dict:
        states = {}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    states = json.load(f)
            except Exception as e:
                logger.error("Error loading scanner state: %s", e)
        for sym in SUPPORTED_PAIRS.keys():
            states.setdefault(sym, dict(DEFAULT_PAIR_STATE))
        return states

    def _save_states(self):
        try:
            atomic_write_json(self.state_file, self.pair_states)
        except Exception as e:
            logger.error("Error saving scanner state: %s", e)
    # ------------------------------------------------------------------
    # Thread control
    # ------------------------------------------------------------------
    def start(self):
        if self.is_running:
            return

        # Cross-process singleton guard: ensure only one scanner thread runs across system
        try:
            self._lock_file = open(SCANNER_LOCK_FILE, 'a+')
            if os.name == 'nt':
                import msvcrt
                try:
                    msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
                except (OSError, IOError):
                    logger.warning("別のBackgroundScannerプロセスが既に起動しているため、スキャナー開始をスキップします。")
                    self._lock_file.close()
                    self._lock_file = None
                    return
            else:
                import fcntl
                try:
                    fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except (OSError, IOError):
                    logger.warning("別のBackgroundScannerプロセスが既に起動しているため、スキャナー開始をスキップします。")
                    self._lock_file.close()
                    self._lock_file = None
                    return
        except Exception as e:
            logger.warning("Could not acquire scanner process lock: %s", e)

        self.is_running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True, name='BackgroundScanner')
        self.thread.start()
        logger.info("Background market scanner started (bar-close aligned, active fallback every %s min).",
                    self.notifier.config.get('check_interval_minutes', self.interval_minutes))

    def stop(self):
        self.is_running = False
        if hasattr(self, '_lock_file') and self._lock_file:
            try:
                if os.name == 'nt':
                    import msvcrt
                    try:
                        msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                    except Exception:
                        pass
                else:
                    import fcntl
                    try:
                        fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_UN)
                    except Exception:
                        pass
                self._lock_file.close()
                self._lock_file = None
            except Exception:
                pass
        logger.info("Background market scanner stopped.")

    def _run_loop(self):
        time.sleep(10)  # let the server boot cleanly
        while self.is_running:
            try:
                self.tick()
            except Exception:
                logger.exception("Scanner tick error")
            for _ in range(TICK_SECONDS):
                if not self.is_running:
                    break
                time.sleep(1)

    # ------------------------------------------------------------------
    # Scheduling
    # ------------------------------------------------------------------
    def _fallback_interval_sec(self) -> int:
        return max(60, int(self.notifier.config.get('check_interval_minutes', self.interval_minutes)) * 60)

    def _is_symbol_active(self, symbol: str) -> bool:
        """Return True if the symbol has an active signal being tracked or an open paper position."""
        if self.portfolio is not None and any(p.get('symbol') == symbol for p in self.portfolio.positions):
            return True
        with self._lock:
            state = self.pair_states.get(symbol, {})
            return state.get('direction') in ('BUY', 'SELL')

    def _is_due(self, symbol: str, now_ts: float) -> tuple:
        """Return (due, force_refresh).
        - Idle (NEUTRAL) symbols scan once per 1h bar close (+ data delay + grace), with a 60m safety fallback.
        - Active (BUY/SELL or open position) symbols also poll every `check_interval_minutes` for timely exits.
        """
        last_attempt = self._last_attempt.get(symbol, 0)
        since = now_ts - last_attempt
        last_bar = self._last_bar_start.get(symbol)
        if last_bar is None:
            return True, False
        delay_min = SUPPORTED_PAIRS[symbol].get('data_delay_min', 0)
        next_bar_ready = last_bar + pd.Timedelta(hours=2) + pd.Timedelta(minutes=delay_min) + pd.Timedelta(seconds=BAR_CLOSE_GRACE_SEC)
        now = pd.Timestamp(now_ts, unit='s', tz='UTC')
        if now >= next_bar_ready and self._new_bar_attempts.get(symbol, 0) < NEW_BAR_MAX_ATTEMPTS and since >= NEW_BAR_RETRY_SEC:
            return True, True
        fallback_sec = self._fallback_interval_sec() if self._is_symbol_active(symbol) else max(3600, self._fallback_interval_sec())
        if since >= fallback_sec:
            return True, False
        return False, False

    def tick(self):
        now_ts = time.time()
        self._retry_pending()
        self._maybe_heartbeat()

        enabled = self.notifier.config.get('enabled', False)
        has_positions = self.portfolio is not None and bool(self.portfolio.positions)
        if not enabled and not has_positions:
            return

        for symbol in SUPPORTED_PAIRS.keys():
            if not self.is_running:
                break
            due, force = self._is_due(symbol, now_ts)
            if due:
                self.scan_symbol(symbol, force_refresh=force, notify=enabled)

    def scan_all_pairs(self):
        """Scan every symbol immediately (kept for compatibility / manual triggering)."""
        logger.info("Running full scan at %s", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        for symbol in SUPPORTED_PAIRS.keys():
            self.scan_symbol(symbol, force_refresh=False, notify=True)

    # ------------------------------------------------------------------
    # Core scan
    # ------------------------------------------------------------------
    def scan_symbol(self, symbol: str, force_refresh: bool = False, notify: bool = True):
        self._last_attempt[symbol] = time.time()
        try:
            df = get_signal_data(symbol, timeframe='1h', force_refresh=force_refresh)
            balance = self.portfolio.balance if self.portfolio is not None else 100000.0
            sig = analyze_low_risk_signal(df, symbol, account_balance=balance)
        except Exception as e:
            self._record_failure(symbol, e)
            return
        self._record_success(symbol)

        # Track the evaluated closed bar for bar-close scheduling
        if 'bar_time' in sig:
            bar_start = pd.Timestamp(sig['bar_time']).tz_localize(JST).tz_convert('UTC')
            prev_bar_start = self._last_bar_start.get(symbol)
            if prev_bar_start is None or bar_start > prev_bar_start:
                self._last_bar_start[symbol] = bar_start
                self._new_bar_attempts[symbol] = 0
            else:
                self._new_bar_attempts[symbol] = self._new_bar_attempts.get(symbol, 0) + 1

        # Paper trading SL/TP using bar High/Low + live price
        if self.portfolio is not None and any(p['symbol'] == symbol for p in self.portfolio.positions):
            try:
                closed = self.portfolio.check_exits_with_bars({symbol: df})
                closed += self.portfolio.update_positions_with_market_prices({symbol: float(df['Close'].iloc[-1])})['auto_closed']
                for rec in closed:
                    logger.info("Paper position auto-closed: %s %s %s", rec['symbol'], rec['reason'], rec['pnl_jpy'])
                    self.notifier.notify_trade_closed(rec)
            except Exception:
                logger.exception("Paper position check failed for %s", symbol)

        # Check early exit opportunities (Early TP / Early SL / Scenario Invalidation)
        if notify:
            try:
                self._check_early_exits(symbol, df, sig)
            except Exception:
                logger.exception("Early exit check failed for %s", symbol)

        if notify:
            self._process_signal(symbol, sig)

    def _check_early_exits(self, symbol: str, df: pd.DataFrame, sig: dict):
        """
        Check whether an active open position (or recently signaled manual trade)
        should receive an Early Take-Profit or Early Stop-Loss alert.
        """
        if not self.notifier.config.get('enabled', False) or not self.notifier.config.get('notify_on_early_exit', True):
            return
        if df is None or len(df) < 2:
            return

        pair_info = SUPPORTED_PAIRS.get(symbol, {})
        current_price = float(df['Close'].iloc[-1])
        idx_utc = df.index.tz_localize('UTC') if df.index.tz is None else df.index.tz_convert('UTC')

        ci = None
        sig_bar_str = sig.get('bar_time') if isinstance(sig, dict) else None
        if sig_bar_str:
            target_utc = _to_utc_timestamp(sig_bar_str)
            if target_utc is not None:
                matches = (idx_utc == target_utc).nonzero()[0]
                if len(matches) > 0:
                    ci = int(matches[-1])
        if ci is None:
            ci = get_closed_bar_index(df, timeframe='1h', data_delay_min=pair_info.get('data_delay_min', 0))
        if ci < 0 or ci >= len(df):
            return

        closed_bar_start = idx_utc[ci]
        closed_bar_end = closed_bar_start + pd.Timedelta(hours=1)

        # 1. Paper portfolio positions check (if portfolio is available)
        paper_positions = [p for p in self.portfolio.positions if p['symbol'] == symbol] if self.portfolio else []
        for pos in paper_positions:
            entry_ts = _to_utc_timestamp(pos.get('entry_time'))
            if entry_ts is not None and closed_bar_end <= entry_ts:
                continue

            side = pos.get('side', 'BUY')
            entry = pos.get('entry_price', current_price)
            sl = pos.get('stop_loss', entry)
            tp = pos.get('take_profit', entry)
            already_notified = pos.get('notified_early_exit')
            prev_max_prog = float(pos.get('max_progress_pct', 0.0) or 0.0)

            exit_res = evaluate_position_exit_signal(
                df, symbol, side, entry, sl, tp,
                closed_idx=ci, current_price=current_price,
                max_progress_pct=prev_max_prog
            )
            new_max_prog = float(exit_res.get('max_progress_pct', prev_max_prog))
            if new_max_prog > prev_max_prog:
                pos['max_progress_pct'] = new_max_prog
                self.portfolio.save()

            sig_type = exit_res.get('signal')
            if sig_type in ('EARLY_TP', 'EARLY_SL') and already_notified != sig_type:
                pos_info = {
                    'symbol': symbol,
                    'name': pair_info.get('name', symbol),
                    'asset_type': pair_info.get('asset_type', 'forex'),
                    'type': sig_type,
                    'side': side,
                    'entry_price': entry,
                    'price': exit_res.get('price', current_price),
                    'pnl_jpy': pos.get('unrealized_pnl', 0),
                    'reason': exit_res.get('reason'),
                    'action_text': exit_res.get('action_text'),
                    'bar_time': exit_res.get('bar_time')
                }
                logger.info("[EARLY EXIT ALERT] %s %s on %s: %s", sig_type, symbol, side, exit_res.get('reason'))
                res = self.notifier.notify_early_exit(pos_info)
                if res.get('status') == 'success':
                    pos['notified_early_exit'] = sig_type
                    self.portfolio.save()

        # 2. Manual trader tracking (when no paper position exists for this symbol)
        if not paper_positions:
            with self._lock:
                state = self.pair_states.get(symbol, {})
                direction = state.get('direction', 'NEUTRAL')
                last_plan = state.get('last_plan')
                already_notified = state.get('notified_exit_type')
                last_notified_bar = state.get('last_notified_bar')
                last_notified_time = state.get('last_notified_time', 0)

                if direction in ('BUY', 'SELL') and last_plan:
                    sig_bar_ts = _to_utc_timestamp(last_notified_bar) if last_notified_bar else None
                    notified_ts = (
                        pd.Timestamp(last_notified_time, unit='s', tz='UTC')
                        if last_notified_time and last_notified_time > 0 else None
                    )

                    # Guard against evaluating the signal bar itself or older bars (e.g. if data feed drops recent bars)
                    if sig_bar_ts is not None and closed_bar_start <= sig_bar_ts:
                        return
                    if notified_ts is not None and closed_bar_end <= notified_ts:
                        return

                    closed_df = df.iloc[:ci + 1]
                    closed_idx_utc = idx_utc[:ci + 1]
                    mask = pd.Series(True, index=closed_df.index)
                    if sig_bar_ts is not None:
                        mask &= (closed_idx_utc > sig_bar_ts)
                    if notified_ts is not None:
                        mask &= ((closed_idx_utc + pd.Timedelta(hours=1)) > notified_ts)

                    valid_bars = closed_df[mask]
                    if valid_bars.empty:
                        return

                    side = direction
                    entry = last_plan.get('entry_price', current_price)
                    sl = last_plan.get('stop_loss', entry)
                    tp = last_plan.get('take_profit', entry)
                    units = last_plan.get('units', 1000)

                    pip_val = pair_info.get('pip_value', 0.0001)
                    decimals = pair_info.get('decimals', 5)
                    quote_curr = pair_info.get('quote_currency', 'USD')
                    jpy_rate = get_jpy_rate(quote_curr)

                    # 2a. Check if actual SL or TP level was reached on any closed bar after the signal
                    reached_type = None
                    exit_price = None
                    reached_bar_time = sig.get('bar_time', '')
                    for bar_ts, bar_row in valid_bars.iterrows():
                        bar_high = float(bar_row['High'])
                        bar_low = float(bar_row['Low'])
                        if side == 'BUY':
                            if bar_low <= sl:
                                reached_type, exit_price = 'SL', sl
                            elif bar_high >= tp:
                                reached_type, exit_price = 'TP', tp
                        else:
                            if bar_high >= sl:
                                reached_type, exit_price = 'SL', sl
                            elif bar_low <= tp:
                                reached_type, exit_price = 'TP', tp
                        if reached_type:
                            reached_bar_time = _bar_time_jst(bar_ts)
                            break

                    if reached_type:
                        diff = (exit_price - entry) if side == 'BUY' else (entry - exit_price)
                        pnl_pips = round(diff / pip_val, 1) if pip_val > 0 else 0.0
                        pnl_jpy = diff * units * jpy_rate

                        data = {
                            'symbol': symbol,
                            'name': pair_info.get('name', symbol),
                            'side': side,
                            'reason_type': reached_type,
                            'entry_price': round(entry, decimals),
                            'exit_price': round(exit_price, decimals),
                            'pnl_pips': pnl_pips,
                            'pnl_jpy': round(pnl_jpy),
                            'bar_time': reached_bar_time
                        }
                        logger.info("[MANUAL SIGNAL REACHED] %s %s on %s: %s pips", reached_type, symbol, side, pnl_pips)
                        res = self.notifier.notify_signal_reached(data)
                        if res.get('status') == 'success' or res.get('status') == 'skipped':
                            state['direction'] = 'NEUTRAL'
                            state['last_action'] = 'NEUTRAL'
                            state['last_plan'] = None
                            state['notified_exit_type'] = None
                            self._save_states()
                        return

                    # 2b. Check dynamic early exit (early TP / early SL / breakeven protection) if not hit yet
                    tp_dist = (tp - entry) if side == 'BUY' else (entry - tp)
                    if tp_dist > 0:
                        best_bar_profit = (
                            float(valid_bars['High'].max()) - entry
                            if side == 'BUY' else
                            entry - float(valid_bars['Low'].min())
                        )
                        bars_peak_pct = round((best_bar_profit / tp_dist) * 100, 1)
                    else:
                        bars_peak_pct = 0.0
                    prev_max_prog = max(float(last_plan.get('max_progress_pct', 0.0) or 0.0), bars_peak_pct)

                    exit_res = evaluate_position_exit_signal(
                        df, symbol, side, entry, sl, tp,
                        closed_idx=ci, current_price=current_price,
                        max_progress_pct=prev_max_prog
                    )
                    new_max_prog = float(exit_res.get('max_progress_pct', prev_max_prog))
                    state_dirty = False
                    if new_max_prog > float(last_plan.get('max_progress_pct', 0.0) or 0.0):
                        last_plan['max_progress_pct'] = new_max_prog
                        state_dirty = True

                    sig_type = exit_res.get('signal')
                    if sig_type in ('EARLY_TP', 'EARLY_SL') and already_notified != sig_type:
                        data = {
                            'symbol': symbol,
                            'name': pair_info.get('name', symbol),
                            'asset_type': pair_info.get('asset_type', 'forex'),
                            'type': sig_type,
                            'side': side,
                            'entry_price': entry,
                            'price': exit_res.get('price', current_price),
                            'reason': exit_res.get('reason'),
                            'action_text': exit_res.get('action_text'),
                            'bar_time': exit_res.get('bar_time')
                        }
                        logger.info("[MANUAL EARLY EXIT ALERT] %s %s on %s: %s", sig_type, symbol, side, exit_res.get('reason'))
                        res = self.notifier.notify_early_exit(data)
                        if res.get('status') == 'success':
                            state['notified_exit_type'] = sig_type
                            state_dirty = True
                    if state_dirty:
                        self._save_states()

    def _process_signal(self, symbol: str, sig: dict):
        action = sig.get('action', 'NEUTRAL')
        conf = sig.get('confidence', 0)
        min_conf = self.notifier.config.get('min_confidence', 60)
        bar_time = sig.get('bar_time', '')

        if action in ('STRONG_BUY', 'BUY'):
            curr_direction = 'BUY'
        elif action in ('STRONG_SELL', 'SELL'):
            curr_direction = 'SELL'
        else:
            curr_direction = 'NEUTRAL'

        with self._lock:
            prev_info = self.pair_states.setdefault(symbol, dict(DEFAULT_PAIR_STATE))
            prev_direction = prev_info.get('direction', 'NEUTRAL')
            last_bar = prev_info.get('last_notified_bar')
            last_time = prev_info.get('last_notified_time', 0)

            # CASE 1: Actionable signal with sufficient strength
            if curr_direction in ('BUY', 'SELL') and conf >= min_conf:
                # Same direction already active: skip duplicate notification
                if curr_direction == prev_direction:
                    return

                is_same_bar_already_notified = (last_bar == bar_time and bar_time != '')
                time_since_last = time.time() - last_time

                # Enforce at least 30 min spacing between signals for the same symbol
                if not is_same_bar_already_notified and time_since_last >= 1800:
                    logger.info("[ALERT] 状態変化検知 [%s]: %s -> %s (%s, 強度: %s, 確定足: %s)",
                                symbol, prev_direction, curr_direction, action, conf, bar_time)
                    self._send_and_commit(symbol, sig, curr_direction)

            # CASE 2: Back to NEUTRAL -> do not reset immediately!
            # The trade may still be in progress waiting for TP, SL, or early exit.
            # Only reset after 24 hours of inactivity or when resolved by TP/SL.
            elif curr_direction == 'NEUTRAL':
                self._pending.pop(symbol, None)
                if prev_direction != 'NEUTRAL':
                    elapsed_hours = (time.time() - last_time) / 3600.0 if last_time else 999.0
                    if elapsed_hours >= 24.0:
                        logger.info("[TIMEOUT RESET] 24時間経過のため状態リセット [%s]: %s -> 様子見 (NEUTRAL)", symbol, prev_direction)
                        prev_info['direction'] = 'NEUTRAL'
                        prev_info['last_action'] = 'NEUTRAL'
                        prev_info['last_plan'] = None
                        prev_info['notified_exit_type'] = None
                        self._save_states()

    def _send_and_commit(self, symbol: str, sig: dict, direction: str) -> bool:
        res = self.notifier.notify_signal(sig)
        logger.info("Notification result [%s]: %s", symbol, res)
        status = res.get('status')
        if status == 'success' or status == 'skipped':
            # 'skipped' = filtered by user settings: treat as handled so it is not retried forever
            plan = sig.get('trade_plan', {})
            self.pair_states[symbol] = {
                'direction': direction,
                'last_action': sig.get('action'),
                'last_notified_bar': sig.get('bar_time'),
                'last_notified_time': time.time(),
                'last_plan': {
                    'entry_price': plan.get('entry_price'),
                    'stop_loss': plan.get('stop_loss'),
                    'take_profit': plan.get('take_profit'),
                    'units': plan.get('recommended_units', 1000)
                },
                'notified_exit_type': None
            }
            self._save_states()
            self._pending.pop(symbol, None)
            return True
        # Failed: keep state unchanged and queue for retry
        entry = self._pending.get(symbol)
        if entry and entry['sig'].get('bar_time') == sig.get('bar_time'):
            entry['attempts'] += 1
        else:
            self._pending[symbol] = {'sig': sig, 'direction': direction, 'attempts': 1}
        return False

    def _retry_pending(self):
        for symbol, entry in list(self._pending.items()):
            if entry['attempts'] >= MAX_SEND_RETRIES:
                logger.error("Giving up notification for %s (bar %s) after %d attempts",
                             symbol, entry['sig'].get('bar_time'), entry['attempts'])
                self._pending.pop(symbol, None)
                continue
            # Only retry while the signal bar is still the latest evaluated bar
            last_bar = self._last_bar_start.get(symbol)
            sig_bar = pd.Timestamp(entry['sig']['bar_time']).tz_localize(JST).tz_convert('UTC')
            if last_bar is not None and last_bar != sig_bar:
                self._pending.pop(symbol, None)
                continue
            with self._lock:
                self._send_and_commit(symbol, entry['sig'], entry['direction'])

    # ------------------------------------------------------------------
    # Health monitoring
    # ------------------------------------------------------------------
    def _record_failure(self, symbol: str, err: Exception):
        n = self._fail_counts.get(symbol, 0) + 1
        self._fail_counts[symbol] = n
        logger.warning("Error scanning %s (%d consecutive): %s", symbol, n, err)
        if n >= FAILURE_ALERT_THRESHOLD and symbol not in self._alerted:
            self._alerted.add(symbol)
            self.notifier.notify_system(f"⚠️ {symbol} の相場データ取得に{n}回連続で失敗しています。\nシグナル監視が停止している可能性があります。\n詳細: {str(err)[:200]}")

    def _record_success(self, symbol: str):
        self._fail_counts[symbol] = 0
        if symbol in self._alerted:
            self._alerted.discard(symbol)
            self.notifier.notify_system(f"✅ {symbol} の相場データ取得が復旧しました。監視を再開しています。")

    def _maybe_heartbeat(self):
        cfg = self.notifier.config
        if not cfg.get('enabled') or not cfg.get('daily_heartbeat', True):
            return
        now = datetime.now(JST)
        if now.hour != int(cfg.get('heartbeat_hour', 8)) or self._last_heartbeat_date == now.date():
            return
        self._last_heartbeat_date = now.date()
        active = [s for s, st in self.pair_states.items() if st.get('direction') != 'NEUTRAL']
        failing = sorted(self._alerted)
        lines = [
            "☀️ 稼働中（デイリー稼働報告）",
            f"監視銘柄: {len(SUPPORTED_PAIRS)}銘柄",
            f"シグナル継続中: {', '.join(active) if active else 'なし'}",
            f"データ取得異常: {', '.join(failing) if failing else 'なし'}",
        ]
        if self.portfolio is not None:
            lines.append(f"仮想口座残高: ¥{int(self.portfolio.balance):,} / 保有 {len(self.portfolio.positions)} 件")
        self.notifier.notify_system("\n".join(lines))
