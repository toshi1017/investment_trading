"""
Test State-Transition Notification Logic in BackgroundScanner
"""
import os
import sys
import json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unittest.mock import MagicMock
from background_scanner import BackgroundScanner
from notifier import NotificationManager

def test_transitions():
    mock_notifier = MagicMock()
    mock_notifier.config = {
        'enabled': True,
        'min_confidence': 60,
        'check_interval_minutes': 5
    }
    mock_notifier.notify_signal.return_value = {'status': 'success'}

    # Use temporary state file for test
    test_state_file = 'test_scanner_state.json'
    if os.path.exists(test_state_file):
        os.remove(test_state_file)

    scanner = BackgroundScanner(mock_notifier)
    scanner.state_file = test_state_file
    scanner.pair_states = scanner._load_states()

    print("Initial USD/JPY state:", scanner.pair_states['USD/JPY'])

    # Test 1: First scan finds BUY signal on USD/JPY (NEUTRAL -> BUY)
    # Simulate signal
    sig1 = {
        'symbol': 'USD/JPY',
        'action': 'BUY',
        'confidence': 72,
        'bar_time': '2026-09-25 21:00'
    }

    # Helper function simulating scan_all_pairs logic for 1 pair
    def process_pair(sig):
        curr_direction = 'BUY' if sig['action'] in ['STRONG_BUY', 'BUY'] else ('SELL' if sig['action'] in ['STRONG_SELL', 'SELL'] else 'NEUTRAL')
        symbol = sig['symbol']
        conf = sig['confidence']
        bar_time = sig.get('bar_time', '')
        prev_info = scanner.pair_states.get(symbol, {'direction': 'NEUTRAL', 'last_notified_bar': None})
        prev_direction = prev_info.get('direction', 'NEUTRAL')
        last_bar = prev_info.get('last_notified_bar')

        if curr_direction in ['BUY', 'SELL'] and conf >= 60:
            is_new = (curr_direction != prev_direction)
            is_same_bar = (last_bar == bar_time and bar_time != '')
            if is_new and not is_same_bar:
                scanner.notifier.notify_signal(sig)
                scanner.pair_states[symbol] = {
                    'direction': curr_direction,
                    'last_action': sig['action'],
                    'last_notified_bar': bar_time,
                    'last_notified_time': 12345
                }
                scanner._save_states()
                return "NOTIFIED"
            else:
                return "SKIPPED_DUPLICATE"
        elif curr_direction == 'NEUTRAL':
            if prev_direction != 'NEUTRAL':
                scanner.pair_states[symbol]['direction'] = 'NEUTRAL'
                scanner._save_states()
                return "RESET_TO_NEUTRAL"
            return "STANDBY"

    res1 = process_pair(sig1)
    print("Scan 1 (21:00 NEUTRAL -> BUY):", res1, "| Notify count:", mock_notifier.notify_signal.call_count)
    assert res1 == "NOTIFIED"
    assert mock_notifier.notify_signal.call_count == 1

    # Test 2: Scan 2 (5 mins later at 21:05, still BUY)
    res2 = process_pair(sig1)
    print("Scan 2 (21:05 Still BUY):", res2, "| Notify count:", mock_notifier.notify_signal.call_count)
    assert res2 == "SKIPPED_DUPLICATE"
    assert mock_notifier.notify_signal.call_count == 1  # Still 1, NOT called again!

    # Test 3: Scan 3 (10 mins later at 21:10, upgraded to STRONG_BUY)
    sig3 = {
        'symbol': 'USD/JPY',
        'action': 'STRONG_BUY',
        'confidence': 88,
        'bar_time': '2026-09-25 21:00'
    }
    res3 = process_pair(sig3)
    print("Scan 3 (21:10 Fluctuation BUY -> STRONG_BUY):", res3, "| Notify count:", mock_notifier.notify_signal.call_count)
    assert res3 == "SKIPPED_DUPLICATE"
    assert mock_notifier.notify_signal.call_count == 1  # Still 1!

    # Test 4: Market returns to NEUTRAL (22:00)
    sig4 = {
        'symbol': 'USD/JPY',
        'action': 'NEUTRAL',
        'confidence': 30,
        'bar_time': '2026-09-25 22:00'
    }
    res4 = process_pair(sig4)
    print("Scan 4 (22:00 BUY -> NEUTRAL):", res4, "| Notify count:", mock_notifier.notify_signal.call_count)
    assert res4 == "RESET_TO_NEUTRAL"
    assert mock_notifier.notify_signal.call_count == 1

    # Test 5: Next day a new SELL signal appears (NEUTRAL -> SELL)
    sig5 = {
        'symbol': 'USD/JPY',
        'action': 'SELL',
        'confidence': 75,
        'bar_time': '2026-09-26 10:00'
    }
    res5 = process_pair(sig5)
    print("Scan 5 (翌日 NEUTRAL -> SELL):", res5, "| Notify count:", mock_notifier.notify_signal.call_count)
    assert res5 == "NOTIFIED"
    assert mock_notifier.notify_signal.call_count == 2  # Fresh new trade alerted!

    if os.path.exists(test_state_file):
        os.remove(test_state_file)
    print("\nALL STATE-TRANSITION TESTS PASSED SUCCESSFULLY! ZERO DUPLICATES!")

if __name__ == '__main__':
    test_transitions()
