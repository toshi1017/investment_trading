"""
Background Market Scanner & Auto-Notification Worker
Runs periodically in a background thread to check low-risk signals for all supported pairs.
Adheres strictly to State-Transition based notifications:
- Notifies EXACTLY ONCE when transitioning from '様子見 (NEUTRAL)' to '買い (BUY)' or '売り (SELL)',
  or on a direct reversal ('BUY' to 'SELL' / 'SELL' to 'BUY').
- NEVER repeats notifications while remaining in the same signal state across 5-minute scans.
- Re-arms for the next notification only after returning to 'NEUTRAL'.
- State is persisted to scanner_state.json across server reboots.
"""

import os
import sys
import json
import time
import threading
from datetime import datetime

# Prevent UnicodeEncodeError on Windows cp932 consoles
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

from trading_engine import SUPPORTED_PAIRS, fetch_pair_data, compute_indicators, analyze_low_risk_signal
from notifier import NotificationManager

STATE_FILE = os.path.join(os.path.dirname(__file__), 'scanner_state.json')

class BackgroundScanner:
    def __init__(self, notifier: NotificationManager, interval_minutes: int = 5):
        self.notifier = notifier
        self.interval_minutes = interval_minutes
        self.is_running = False
        self.thread = None
        self.state_file = STATE_FILE
        # State per pair: { 'USD/JPY': {'direction': 'NEUTRAL', 'last_action': 'NEUTRAL', 'last_notified_bar': None, 'last_notified_time': 0} }
        self.pair_states = self._load_states()

    def _load_states(self) -> dict:
        states = {}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r', encoding='utf-8') as f:
                    states = json.load(f)
            except Exception as e:
                print(f"[Scanner] Error loading scanner state: {e}")
        
        # Ensure default entries for all pairs
        for sym in SUPPORTED_PAIRS.keys():
            if sym not in states:
                states[sym] = {
                    'direction': 'NEUTRAL',
                    'last_action': 'NEUTRAL',
                    'last_notified_bar': None,
                    'last_notified_time': 0
                }
        return states

    def _save_states(self):
        try:
            with open(self.state_file, 'w', encoding='utf-8') as f:
                json.dump(self.pair_states, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"[Scanner] Error saving scanner state: {e}")

    def start(self):
        if self.is_running:
            return
        self.is_running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        print(f"[Scanner] Background market scanner started. Scanning every {self.interval_minutes} minutes.")

    def stop(self):
        self.is_running = False
        print("[Scanner] Background market scanner stopped.")

    def _run_loop(self):
        # Initial sleep of 10s to let server boot cleanly
        time.sleep(10)
        while self.is_running:
            try:
                if self.notifier.config.get('enabled', False):
                    self.scan_all_pairs()
            except Exception as e:
                print(f"[Scanner Error] {e}")

            # Sleep interval (configurable in notifier settings)
            interval_sec = max(60, int(self.notifier.config.get('check_interval_minutes', 5)) * 60)
            for _ in range(interval_sec):
                if not self.is_running:
                    break
                time.sleep(1)

    def scan_all_pairs(self):
        now_dt = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        print(f"[Scanner] Running scheduled scan at {now_dt} (5分毎スキャン)...")
        now_ts = time.time()

        for symbol in SUPPORTED_PAIRS.keys():
            try:
                # 1h timeframe analysis based on 確定足
                df = fetch_pair_data(symbol, timeframe='1h', limit=70)
                df = compute_indicators(df)
                sig = analyze_low_risk_signal(df, symbol)

                action = sig.get('action', 'NEUTRAL')
                conf = sig.get('confidence', 0)
                min_conf = self.notifier.config.get('min_confidence', 60)
                bar_time = sig.get('bar_time', '')

                # Categorize into Direction: 'BUY', 'SELL', or 'NEUTRAL'
                if action in ['STRONG_BUY', 'BUY']:
                    curr_direction = 'BUY'
                elif action in ['STRONG_SELL', 'SELL']:
                    curr_direction = 'SELL'
                else:
                    curr_direction = 'NEUTRAL'

                prev_info = self.pair_states.get(symbol, {
                    'direction': 'NEUTRAL',
                    'last_action': 'NEUTRAL',
                    'last_notified_bar': None,
                    'last_notified_time': 0
                })
                prev_direction = prev_info.get('direction', 'NEUTRAL')
                last_bar = prev_info.get('last_notified_bar')

                # CASE 1: Signal is Actionable (BUY or SELL) with sufficient safety confidence
                if curr_direction in ['BUY', 'SELL'] and conf >= min_conf:
                    # Check if this is a NEW transition (様子見 ➜ 買い/売り, or 売り ➜ 買い 反転)
                    is_new_transition = (curr_direction != prev_direction)

                    # Also guard against re-notifying the exact same 1-hour bar
                    is_same_bar_already_notified = (last_bar == bar_time and bar_time != '')

                    if is_new_transition and not is_same_bar_already_notified:
                        print(f"[Scanner] [ALERT] 状態変化検知 [{symbol}]: {prev_direction} -> {curr_direction} ({action}, 安全度: {conf}%, 確定足: {bar_time})")
                        res = self.notifier.notify_signal(sig)
                        print(f"[Scanner] Notification result: {res}")

                        # Update state to current direction and record bar
                        self.pair_states[symbol] = {
                            'direction': curr_direction,
                            'last_action': action,
                            'last_notified_bar': bar_time,
                            'last_notified_time': now_ts
                        }
                        self._save_states()
                    else:
                        # Already notified for this ongoing trend. DO NOT repeat notification!
                        # This guarantees exactly 1 notification even if scanned every 5 minutes.
                        pass

                # CASE 2: Signal has returned to NEUTRAL (様子見)
                elif curr_direction == 'NEUTRAL':
                    if prev_direction != 'NEUTRAL':
                        print(f"[Scanner] [RESET] 状態変化 [{symbol}]: {prev_direction} -> 様子見 (NEUTRAL). 次のシグナル発生まで待機状態にリセットしました。")
                        self.pair_states[symbol]['direction'] = 'NEUTRAL'
                        self.pair_states[symbol]['last_action'] = 'NEUTRAL'
                        self._save_states()

            except Exception as e:
                print(f"[Scanner] Error scanning {symbol}: {e}")
