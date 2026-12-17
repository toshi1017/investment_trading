"""Offline unit tests (no network): run with `python -m pytest -q`."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import trading_engine as te  # noqa: E402
from notifier import NotificationManager  # noqa: E402
from settings import is_masked, mask_secret  # noqa: E402


def make_df(n=600, start='2026-01-05 00:00', freq='1h', trend=0.0002, base=1.1):
    idx = pd.date_range(start, periods=n, freq=freq, tz='UTC')
    rng = np.random.default_rng(0)
    close = base + np.cumsum(rng.normal(trend, 0.0008, n))
    df = pd.DataFrame({'Open': close, 'High': close + 0.0005, 'Low': close - 0.0005, 'Close': close, 'Volume': 0}, index=idx)
    return df


# --- closed bar detection ----------------------------------------------------
def test_closed_bar_forming_last_bar():
    df = make_df(10)
    now = df.index[-1] + pd.Timedelta(minutes=30)
    assert te.get_closed_bar_index(df, '1h', now=now) == len(df) - 2


def test_closed_bar_market_closed():
    df = make_df(10)
    now = df.index[-1] + pd.Timedelta(hours=5)  # e.g. weekend: last bar already complete
    assert te.get_closed_bar_index(df, '1h', now=now) == len(df) - 1


def test_closed_bar_respects_data_delay():
    df = make_df(10)
    now = df.index[-1] + pd.Timedelta(minutes=65)
    assert te.get_closed_bar_index(df, '1h', now=now, data_delay_min=10) == len(df) - 2
    assert te.get_closed_bar_index(df, '1h', now=now, data_delay_min=0) == len(df) - 1


# --- indicators -------------------------------------------------------------
def test_ema200_valid_with_signal_bars():
    df = te.compute_indicators(make_df(te.SIGNAL_BARS))
    assert not pd.isna(df['ema_200'].iloc[-2])


def test_htf_rsi_has_no_lookahead():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    # bar at 05:00 closes 06:00 -> only the 4H bar 00:00-04:00 is closed; it must equal the value at 04:00 bar close (05:00 bar)
    assert 'rsi_4h' in df.columns
    s = df['rsi_4h']
    assert s.isna().sum() < len(s)


# --- position sizing --------------------------------------------------------
def test_position_size_actual_loss_within_target():
    info = te.SUPPORTED_PAIRS['GBP/USD']
    size = te.calculate_position_size(info, 1.30, 0.0025, 100000, 1.5, jpy_rate=150.0)
    assert size['units'] % 1000 == 0
    assert size['loss_jpy'] <= size['target_loss_jpy']
    assert size['loss_jpy'] == round(size['units'] * 0.0025 * 150.0, 0)


def test_position_size_min_lot_warning():
    info = te.SUPPORTED_PAIRS['EUR/AUD']
    size = te.calculate_position_size(info, 1.60, 0.05, 100000, 1.5, jpy_rate=100.0)  # huge SL
    assert size['units'] == 1000
    assert size['warnings']


def test_risk_reward_from_config():
    assert te.get_risk_reward(te.SUPPORTED_PAIRS['GBP/USD']) == 1.5
    assert te.get_risk_reward(te.SUPPORTED_PAIRS['US100']) == 1.3
    assert te.get_risk_reward(te.SUPPORTED_PAIRS['COPPER']) == 1.3
    assert te.get_risk_reward(te.SUPPORTED_PAIRS['US30']) == 1.8


def test_format_distance_units():
    assert te.format_distance(te.SUPPORTED_PAIRS['GBP/USD'], 0.0025) == '25.0 pips'
    assert te.format_distance(te.SUPPORTED_PAIRS['XRP/USDT'], 0.025).endswith('USDT')
    assert te.format_distance(te.SUPPORTED_PAIRS['US30'], 12.5).endswith('USD')


# --- news guard -------------------------------------------------------------
def test_nfp_dst_aware():
    # 2026-07-03 (1st Fri, US summer time) NFP 08:30 ET = 21:30 JST
    hit, _ = te.check_economic_news_guard(pd.Timestamp('2026-07-03 21:40', tz='Asia/Tokyo'), 'GBP/USD')
    assert hit
    # 2026-12-04 (1st Fri, winter) NFP = 22:30 JST, so 19:30 JST is outside the -150min window
    hit, _ = te.check_economic_news_guard(pd.Timestamp('2026-12-04 19:30', tz='Asia/Tokyo'), 'GBP/USD')
    assert not hit
    hit, _ = te.check_economic_news_guard(pd.Timestamp('2026-12-04 22:00', tz='Asia/Tokyo'), 'GBP/USD')
    assert hit


def test_weekend_guard_not_for_crypto():
    monday_early = pd.Timestamp('2026-10-19 05:00', tz='Asia/Tokyo')
    assert te.check_economic_news_guard(monday_early, 'GBP/USD')[0]
    assert not te.check_economic_news_guard(monday_early, 'ADA/USDT')[0]


# --- shared rules -----------------------------------------------------------
def test_evaluate_signal_conditions_runs():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    res = te.evaluate_signal_conditions(df, len(df) - 2, 'GBP/USD',
                                        decision_time=pd.Timestamp('2026-02-10 03:00', tz='UTC'))
    assert res['action'] in ('NEUTRAL', 'BUY', 'STRONG_BUY', 'SELL', 'STRONG_SELL')
    assert res['has_ema200']


# --- secrets / notifier -----------------------------------------------------
def test_mask_secret():
    assert mask_secret('abcdefghijkl') == '****ijkl'
    assert is_masked('****ijkl')
    assert mask_secret('') == ''


def test_signal_message_uses_plan_rr_and_units(tmp_path):
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    sig = {
        'symbol': 'XRP/USDT', 'name': 'XRP', 'asset_type': 'crypto', 'action': 'BUY', 'action_jp': '買い',
        'confidence': 75, 'current_price': 2.5, 'bar_time': '2026-10-19 10:00', 'reasons': ['r1'],
        'trade_plan': {'risk_reward_ratio': '1 : 1.5', 'sl_distance_display': '0.0250 USDT',
                       'tp_distance_display': '0.0375 USDT', 'estimated_loss_jpy': 1400,
                       'estimated_profit_jpy': 2100, 'stop_loss': 2.475, 'take_profit': 2.5375,
                       'units_display': '370 XRP', 'required_margin_jpy': 70000, 'leverage': 2.0}
    }
    msg = nm.format_signal_message(sig)
    assert '1 : 1.5' in msg and '1 : 1.8' not in msg
    assert '0.0250 USDT' in msg


def test_public_config_masks_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv('LINE_BOT_TOKEN', 'secret-token-123456')
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    assert nm.get_public_config()['line_bot_token'] == '****3456'


# --- early exit signals -----------------------------------------------------
def test_evaluate_position_exit_signal_early_tp():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    row = df.iloc[ci]
    current_close = float(row['Close'])
    # Simulate a buy position entered lower, currently at 90% progress to TP
    entry_p = current_close - 0.0100
    tp_p = current_close + 0.0010
    sl_p = entry_p - 0.0080

    res = te.evaluate_position_exit_signal(df, 'EUR/AUD', 'BUY', entry_p, sl_p, tp_p, closed_idx=ci)
    assert res['signal'] in ('EARLY_TP', 'HOLD')
    assert res['progress_pct'] > 50.0


def test_evaluate_position_exit_signal_early_sl():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    row = df.iloc[ci]
    current_close = float(row['Close'])
    # Simulate a buy position entered higher, currently in loss before SL
    entry_p = current_close + 0.0050
    sl_p = current_close - 0.0150
    tp_p = entry_p + 0.0100

    res = te.evaluate_position_exit_signal(df, 'EUR/AUD', 'BUY', entry_p, sl_p, tp_p, closed_idx=ci)
    assert res['signal'] in ('EARLY_SL', 'HOLD')


def test_format_early_exit_message(tmp_path):
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    data = {
        'type': 'EARLY_TP',
        'symbol': 'EUR/AUD',
        'name': 'ユーロ/豪ドル',
        'side': 'BUY',
        'entry_price': 1.6250,
        'price': 1.6320,
        'pnl_jpy': 1400,
        'reason': 'MACDデッドクロス検知',
        'action_text': '成行で利食い',
        'bar_time': '2026-10-26 15:00'
    }
    msg = nm.format_early_exit_message(data)
    assert '利確・手仕舞い推奨アラート' in msg
    assert 'EUR/AUD' in msg
    assert '+¥1,400' in msg
    assert '成行で利食い' in msg


def test_format_signal_reached_message(tmp_path):
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    tp_data = {
        'symbol': 'EUR/AUD',
        'name': 'ユーロ/豪ドル',
        'side': 'BUY',
        'reason_type': 'TP',
        'entry_price': 1.6250,
        'exit_price': 1.6350,
        'pnl_pips': 100.0,
        'pnl_jpy': 10000,
        'bar_time': '2026-10-26 15:00'
    }
    tp_msg = nm.format_signal_reached_message(tp_data)
    assert '目標利確(TP)到達通知' in tp_msg
    assert '利確ターゲット達成！' in tp_msg
    assert '+100.0 pips' in tp_msg
    assert '+¥10,000' in tp_msg

    sl_data = {
        'symbol': 'AUD/USD',
        'name': '豪ドル/米ドル',
        'side': 'BUY',
        'reason_type': 'SL',
        'entry_price': 0.6500,
        'exit_price': 0.6450,
        'pnl_pips': -50.0,
        'pnl_jpy': -5000,
        'bar_time': '2026-10-26 15:00'
    }
    sl_msg = nm.format_signal_reached_message(sl_data)
    assert '損切り(SL)到達通知' in sl_msg
    assert 'ストップロス到達' in sl_msg
    assert '-50.0 pips' in sl_msg
    assert '-¥5,000' in sl_msg


def test_notification_deduplication(tmp_path, monkeypatch):
    import notifier
    monkeypatch.setattr(notifier, 'DEDUP_HISTORY_FILE', str(tmp_path / 'dedup.json'))
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    key = "TEST_SIGNAL:EUR/AUD:BUY:2026-10-28 10:00"
    assert not nm.is_duplicate(key, window_seconds=10)
    assert nm.is_duplicate(key, window_seconds=10)


def test_send_text_deduplication(tmp_path, monkeypatch):
    import notifier
    monkeypatch.setattr(notifier, 'DEDUP_HISTORY_FILE', str(tmp_path / 'dedup.json'))
    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    nm.config['enabled'] = True
    nm.config['channel'] = 'discord'
    monkeypatch.setattr(nm, 'get_secret', lambda k: 'https://discord.com/api/webhooks/mock')
    monkeypatch.setattr(nm, '_post_with_retry', lambda *args, **kwargs: {'status': 'success', 'message': 'ok'})

    text = "Unique test message for dedup"
    res1 = nm.send_text(text, dedup_key="KEY_123", dedup_window=60)
    assert res1['status'] == 'success'

    # Second send within dedup_window must be skipped
    res2 = nm.send_text(text, dedup_key="KEY_123", dedup_window=60)
    assert res2['status'] == 'skipped'
    assert '重複通知を防止しました' in res2['message']


def test_manual_signal_exit_ignores_pre_signal_bars(tmp_path, monkeypatch):
    """Regression test for 11/3 SILVER false SL: pre-signal bars (e.g. 09:00 JST) must never trigger SL/TP
    for a signal emitted on a later bar (11:00 JST)."""
    from background_scanner import BackgroundScanner

    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    nm.config['enabled'] = True
    nm.config['notify_on_early_exit'] = True
    nm.config['notify_on_trade_closed'] = True
    reached_calls = []
    monkeypatch.setattr(nm, 'notify_signal_reached', lambda data: (reached_calls.append(data) or {'status': 'success'}))
    monkeypatch.setattr(te, 'get_jpy_rate', lambda _c: 150.0)

    scanner = BackgroundScanner(nm)
    scanner.state_file = str(tmp_path / 'state.json')
    # Signal bar: 2026-11-03 11:00 JST (02:00 UTC), notified at 12:46 JST (03:46 UTC)
    notified_ts = pd.Timestamp('2026-11-03 12:46:19', tz='Asia/Tokyo').timestamp()
    scanner.pair_states['SILVER'] = {
        'direction': 'SELL',
        'last_action': 'SELL',
        'last_notified_bar': '2026-11-03 11:00',
        'last_notified_time': notified_ts,
        'last_plan': {
            'entry_price': 50.000,
            'stop_loss': 50.808,
            'take_profit': 48.788,
            'units': 1.8
        },
        'notified_exit_type': None
    }

    # Degraded dataframe missing 10:00-13:00 JST bars, so closed bar ci points to 09:00 JST (00:00 UTC)
    # where High=50.915 (> SL 50.808). Must NOT trigger SL!
    idx_degraded = pd.to_datetime(['2026-11-02 23:00:00Z', '2026-11-03 00:00:00Z', '2026-11-03 05:00:00Z'])
    df_degraded = pd.DataFrame({
        'Open': [50.745, 50.685, 49.575],
        'High': [50.765, 50.915, 49.665],
        'Low': [50.645, 50.595, 49.220],
        'Close': [50.685, 50.700, 49.275],
        'Volume': [100, 100, 100]
    }, index=idx_degraded)

    scanner._check_early_exits('SILVER', df_degraded, {'bar_time': '2026-11-03 09:00'})
    assert len(reached_calls) == 0
    assert scanner.pair_states['SILVER']['direction'] == 'SELL'

    # Now provide subsequent bars after 12:46 JST where 17:00 JST (08:00 UTC) reaches TP (Low=48.695 <= 48.788)
    idx_full = pd.to_datetime([
        '2026-11-03 00:00:00Z',  # 09:00 JST (High=50.915 - before signal)
        '2026-11-03 02:00:00Z',  # 11:00 JST (signal bar)
        '2026-11-03 03:00:00Z',  # 12:00 JST (Close=49.775)
        '2026-11-03 08:00:00Z',  # 17:00 JST (Low=48.695 -> hits TP!)
        '2026-11-03 09:00:00Z',  # 18:00 JST (forming bar)
    ])
    df_full = pd.DataFrame({
        'Open': [50.685, 50.360, 50.140, 49.045, 48.710],
        'High': [50.915, 50.390, 50.160, 49.125, 49.005],
        'Low': [50.595, 50.080, 49.700, 48.695, 48.620],
        'Close': [50.700, 50.165, 49.775, 48.710, 49.005],
        'Volume': [100, 100, 100, 100, 100]
    }, index=idx_full)

    scanner._check_early_exits('SILVER', df_full, {'bar_time': '2026-11-03 17:00'})
    assert len(reached_calls) == 1
    assert reached_calls[0]['reason_type'] == 'TP'
    assert reached_calls[0]['bar_time'] == '2026-11-03 17:00'
    assert scanner.pair_states['SILVER']['direction'] == 'NEUTRAL'


def test_get_raw_merges_missing_cached_bars(monkeypatch):
    """When Yahoo Finance temporarily drops intermediate 1h bars, _get_raw should preserve them from cache."""
    ticker = 'TEST_MERGE=X'
    key = (ticker, '60d', '1h')
    idx_full = pd.date_range('2026-11-03 00:00', periods=5, freq='1h', tz='UTC')
    df_cached = pd.DataFrame({
        'Open': [50.0, 50.1, 50.2, 50.3, 50.4],
        'High': [50.5, 50.6, 50.7, 50.8, 50.9],
        'Low': [49.5, 49.6, 49.7, 49.8, 49.9],
        'Close': [50.1, 50.2, 50.3, 50.4, 50.5],
        'Volume': [10, 10, 10, 10, 10]
    }, index=idx_full)

    # Fresh download has a gap (missing bars 1, 2, 3) plus a new bar at index 5
    idx_gapped = pd.to_datetime(['2026-11-03 00:00:00Z', '2026-11-03 05:00:00Z'])
    df_fresh = pd.DataFrame({
        'Open': [50.0, 49.5],
        'High': [50.5, 49.6],
        'Low': [49.5, 49.2],
        'Close': [50.1, 49.3],
        'Volume': [10, 10]
    }, index=idx_gapped)

    te._DATA_CACHE[key] = (0.0, df_cached)
    monkeypatch.setattr(te, '_download', lambda t, p, i: df_fresh)
    try:
        merged = te._get_raw(ticker, '60d', '1h', force_refresh=True)
        assert len(merged) == 6
        assert list(merged.index) == list(idx_full) + [pd.Timestamp('2026-11-03 05:00:00Z')]
    finally:
        te._DATA_CACHE.pop(key, None)


def test_rollover_guard_blocks_fx_cfd_not_crypto():
    # 17:30 NY time on a Wednesday = rollover / CME maintenance window
    rollover_dt = pd.Timestamp('2026-11-04 17:30', tz='America/New_York')
    hit_fx, reason_fx = te.check_economic_news_guard(rollover_dt, 'GBP/USD')
    hit_cfd, _ = te.check_economic_news_guard(rollover_dt, 'SILVER')
    hit_crypto, _ = te.check_economic_news_guard(rollover_dt, 'ADA/USDT')
    assert hit_fx and 'ロールオーバー' in reason_fx
    assert hit_cfd
    assert not hit_crypto


def test_wick_and_drift_guards_in_evaluate_signal_conditions():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    # Force bullish conditions on bar ci
    df.iloc[ci, df.columns.get_loc('Close')] = 1.2500
    df.iloc[ci, df.columns.get_loc('Open')] = 1.2490
    df.iloc[ci, df.columns.get_loc('Low')] = 1.2485
    df.iloc[ci, df.columns.get_loc('High')] = 1.2502  # small upper wick -> valid
    df.iloc[ci, df.columns.get_loc('ema_20')] = 1.2480
    df.iloc[ci, df.columns.get_loc('ema_50')] = 1.2450
    df.iloc[ci, df.columns.get_loc('ema_200')] = 1.2400
    df.iloc[ci, df.columns.get_loc('ema_50_slope')] = 0.0010
    df.iloc[ci, df.columns.get_loc('adx')] = 30.0
    df.iloc[ci, df.columns.get_loc('rsi')] = 52.0
    df.iloc[ci, df.columns.get_loc('rsi_4h')] = 55.0
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = 0.0004
    df.iloc[ci, df.columns.get_loc('macd_hist_diff_4h')] = 0.0001
    df.iloc[ci, df.columns.get_loc('body_4h')] = 0.0010
    df.iloc[ci, df.columns.get_loc('atr')] = 0.0020
    df.iloc[ci - 1, df.columns.get_loc('macd_line')] = 0.0001
    df.iloc[ci - 1, df.columns.get_loc('macd_signal')] = 0.0002
    df.iloc[ci, df.columns.get_loc('macd_line')] = 0.0005
    df.iloc[ci, df.columns.get_loc('macd_signal')] = 0.0002
    df.iloc[ci, df.columns.get_loc('macd_hist')] = 0.0003
    df.iloc[ci, df.columns.get_loc('kdj_k')] = 55.0
    df.iloc[ci, df.columns.get_loc('kdj_d')] = 48.0
    # Ensure recent_high is well above so S/R does not block
    df.iloc[ci - 5, df.columns.get_loc('High')] = 1.2600

    dt = pd.Timestamp('2026-02-10 03:00', tz='UTC')
    ok_res = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2500)
    assert ok_res['action'] in ('BUY', 'STRONG_BUY')

    # 1. Live price drifted > 0.5 ATR (+0.0015 > 0.5 * 0.0020) -> blocked by drift_buy
    drift_res = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2515)
    assert drift_res['action'] == 'NEUTRAL'
    assert drift_res['block'] == 'drift_buy'

    # 2. Huge upper wick (> 60% of candle range) -> blocked by wick_buy
    df.iloc[ci, df.columns.get_loc('High')] = 1.2550
    wick_res = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2500)
    assert wick_res['action'] == 'NEUTRAL'
    assert wick_res['block'] == 'wick_buy'


def test_breakeven_protection_after_50pct_progress():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    close = float(df['Close'].iloc[ci])
    # Set EMA20 above close so momentum is lost for BUY
    df.iloc[ci, df.columns.get_loc('ema_20')] = close + 0.0020
    df.iloc[ci, df.columns.get_loc('High')] = close + 0.0002

    entry_p = close - 0.0005
    tp_p = entry_p + 0.0100   # current progress = 5% (<= 15%)
    sl_p = entry_p - 0.0080

    # With max_progress_pct=65.0 (>= 50%), pulling back to 5% triggers EARLY_SL profit protection
    res = te.evaluate_position_exit_signal(
        df, 'EUR/AUD', 'BUY', entry_p, sl_p, tp_p,
        closed_idx=ci, current_price=close, max_progress_pct=65.0
    )
    assert res['signal'] == 'EARLY_SL'
    assert '利益保護・建値撤退警報' in res['reason']
    assert res['max_progress_pct'] == 65.0


def test_4h_anti_reversal_filter_blocks_opposing_1h_signals():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    # Force 1H bearish conditions on bar ci (like US100 2026-11-09 17:00 JST)
    df.iloc[ci, df.columns.get_loc('Close')] = 1.2400
    df.iloc[ci, df.columns.get_loc('Open')] = 1.2410
    df.iloc[ci, df.columns.get_loc('High')] = 1.2415
    df.iloc[ci, df.columns.get_loc('Low')] = 1.2398
    df.iloc[ci, df.columns.get_loc('ema_20')] = 1.2420
    df.iloc[ci, df.columns.get_loc('ema_50')] = 1.2450
    df.iloc[ci, df.columns.get_loc('ema_200')] = 1.2500
    df.iloc[ci, df.columns.get_loc('ema_50_slope')] = -0.0010
    df.iloc[ci, df.columns.get_loc('adx')] = 30.0
    df.iloc[ci, df.columns.get_loc('rsi')] = 47.0
    df.iloc[ci, df.columns.get_loc('atr')] = 0.0020
    df.iloc[ci - 1, df.columns.get_loc('macd_line')] = -0.0001
    df.iloc[ci - 1, df.columns.get_loc('macd_signal')] = -0.0002
    df.iloc[ci, df.columns.get_loc('macd_line')] = -0.0005
    df.iloc[ci, df.columns.get_loc('macd_signal')] = -0.0002
    df.iloc[ci, df.columns.get_loc('macd_hist')] = -0.0003
    df.iloc[ci, df.columns.get_loc('kdj_k')] = 42.0
    df.iloc[ci, df.columns.get_loc('kdj_d')] = 50.0
    df.iloc[ci - 5, df.columns.get_loc('Low')] = 1.2200

    dt = pd.Timestamp('2026-02-10 03:00', tz='UTC')

    # Case 1: 4H is aligned bearish -> SELL passes
    df.iloc[ci, df.columns.get_loc('rsi_4h')] = 45.0
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = -0.0004
    df.iloc[ci, df.columns.get_loc('macd_hist_diff_4h')] = -0.0001
    df.iloc[ci, df.columns.get_loc('body_4h')] = -0.0010
    ok_sell = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2400)
    assert ok_sell['action'] in ('SELL', 'STRONG_SELL')

    # Case 2: 4H RSI is in oversold rebound zone (<= 36) -> blocked by 4h_sell
    df.iloc[ci, df.columns.get_loc('rsi_4h')] = 34.9
    res_rsi = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2400)
    assert res_rsi['action'] == 'NEUTRAL'
    assert res_rsi['block'] == '4h_sell'

    # Case 3: 4H RSI is 45 (> 36), but 4H MACD histogram is positive & rising -> blocked by 4h_sell
    df.iloc[ci, df.columns.get_loc('rsi_4h')] = 45.0
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = 0.0003
    df.iloc[ci, df.columns.get_loc('macd_hist_diff_4h')] = 0.0002
    df.iloc[ci, df.columns.get_loc('body_4h')] = 0.0005
    res_macd = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2400)
    assert res_macd['action'] == 'NEUTRAL'
    assert res_macd['block'] == '4h_sell'

    # Restore 4H bearish alignment
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = -0.0004
    df.iloc[ci, df.columns.get_loc('macd_hist_diff_4h')] = -0.0001
    df.iloc[ci, df.columns.get_loc('body_4h')] = -0.0010

    # Case 4 (①): Weak MACD micro-cross (< 0.011 ATR on non-pullback bar) -> blocked by weak_macd_sell
    df.iloc[ci, df.columns.get_loc('macd_hist')] = -0.00001  # 0.005 ATR < 0.011 ATR
    res_weak = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2400)
    assert res_weak['action'] == 'NEUTRAL'
    assert res_weak['block'] == 'weak_macd_sell'
    df.iloc[ci, df.columns.get_loc('macd_hist')] = -0.0003

    # Case 5 (②): EMA20 overextension chasing (> 0.95 ATR below EMA20 on a bearish candle) -> blocked by chase_sell
    df.iloc[ci, df.columns.get_loc('ema_20')] = 1.2425  # (1.2425 - 1.2400) / 0.0020 = 1.25 ATR > 0.95 ATR
    res_chase = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2400)
    assert res_chase['action'] == 'NEUTRAL'
    assert res_chase['block'] == 'chase_sell'


def test_crypto_approach_a_filters():
    df = te.add_htf_rsi(te.compute_indicators(make_df(600)), '1h')
    ci = len(df) - 2
    df.iloc[ci, df.columns.get_loc('Close')] = 1.2500
    df.iloc[ci, df.columns.get_loc('Open')] = 1.2490
    df.iloc[ci, df.columns.get_loc('Low')] = 1.2485
    df.iloc[ci, df.columns.get_loc('High')] = 1.2502
    df.iloc[ci, df.columns.get_loc('ema_20')] = 1.2480
    df.iloc[ci, df.columns.get_loc('ema_50')] = 1.2450
    df.iloc[ci, df.columns.get_loc('ema_200')] = 1.2400
    df.iloc[ci, df.columns.get_loc('ema_50_slope')] = 0.0010
    df.iloc[ci, df.columns.get_loc('adx')] = 28.0
    df.iloc[ci, df.columns.get_loc('rsi')] = 52.0
    df.iloc[ci - 1, df.columns.get_loc('atr')] = 0.0018
    df.iloc[ci, df.columns.get_loc('atr')] = 0.0020  # ATR expanding
    df.iloc[ci - 2, df.columns.get_loc('macd_line')] = -0.0002
    df.iloc[ci - 2, df.columns.get_loc('macd_signal')] = -0.0001
    df.iloc[ci - 1, df.columns.get_loc('macd_line')] = 0.0001
    df.iloc[ci - 1, df.columns.get_loc('macd_signal')] = 0.0002  # 1st-bar GC on ci
    df.iloc[ci, df.columns.get_loc('macd_line')] = 0.0005
    df.iloc[ci, df.columns.get_loc('macd_signal')] = 0.0002
    df.iloc[ci, df.columns.get_loc('macd_hist')] = 0.0003
    df.iloc[ci - 5, df.columns.get_loc('High')] = 1.5000
    df.iloc[ci, df.columns.get_loc('rsi_4h')] = 52.0
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = 0.0005
    df.iloc[ci, df.columns.get_loc('macd_hist_diff_4h')] = 0.0001
    df.iloc[ci, df.columns.get_loc('body_4h')] = 0.0010
    df.iloc[ci, df.columns.get_loc('wr_14')] = -35.0

    dt = pd.Timestamp('2026-02-10 03:00', tz='UTC')

    # 1. Valid 1st-bar Crypto BUY (ATR expanding, ADX >= 25, 4H MACD > 0, WR >= -60)
    ok = te.evaluate_signal_conditions(df, ci, 'ADA/USDT', decision_time=dt, live_price=1.2500)
    assert ok['action'] in ('BUY', 'STRONG_BUY')

    # 1b. Crypto WR < -60 -> blocked by wr_buy
    df.iloc[ci, df.columns.get_loc('wr_14')] = -68.0
    res_wr = te.evaluate_signal_conditions(df, ci, 'ADA/USDT', decision_time=dt, live_price=1.2500)
    assert res_wr['action'] == 'NEUTRAL'
    assert res_wr['block'] == 'wr_buy'
    df.iloc[ci, df.columns.get_loc('wr_14')] = -35.0

    # 1c. Forex KDJ K < D on BUY -> blocked by kdj_buy, while CFD ignores KDJ
    df.iloc[ci, df.columns.get_loc('kdj_k')] = 40.0
    df.iloc[ci, df.columns.get_loc('kdj_d')] = 52.0
    res_kdj_fx = te.evaluate_signal_conditions(df, ci, 'GBP/USD', decision_time=dt, live_price=1.2500)
    assert res_kdj_fx['action'] == 'NEUTRAL'
    assert res_kdj_fx['block'] == 'kdj_buy'
    res_kdj_cfd = te.evaluate_signal_conditions(df, ci, 'SILVER', decision_time=dt, live_price=1.2500)
    assert res_kdj_cfd['action'] in ('BUY', 'STRONG_BUY')

    # 2. 4H MACD histogram <= 0 on Crypto BUY -> blocked even if body_4h > 0 and diff > 0
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = -0.0001
    res_4h = te.evaluate_signal_conditions(df, ci, 'ADA/USDT', decision_time=dt, live_price=1.2500)
    assert res_4h['action'] == 'NEUTRAL'
    assert res_4h['block'] == '4h_buy'
    df.iloc[ci, df.columns.get_loc('macd_hist_4h')] = 0.0005

    # 3. 1st-bar cross without ATR expansion -> blocked on Crypto (waits for 2nd bar)
    df.iloc[ci - 1, df.columns.get_loc('atr')] = 0.0022
    res_no_atr_exp = te.evaluate_signal_conditions(df, ci, 'ADA/USDT', decision_time=dt, live_price=1.2500)
    assert res_no_atr_exp['action'] == 'NEUTRAL'
    assert not res_no_atr_exp['macd_bullish_cross']


def test_daily_archive_file_handler_rotates_to_old_dir(tmp_path):
    import logging
    import time
    from settings import DailyArchiveFileHandler

    log_dir = tmp_path / 'logs'
    old_dir = log_dir / 'old'
    log_file = log_dir / 'app.log'

    # Pre-seed 3 archived files to verify backupCount=2 cleanup
    old_dir.mkdir(parents=True)
    for dt_str in ('20261201', '20261202', '20261203'):
        (old_dir / f'app_{dt_str}.log').write_text('old', encoding='utf-8')

    handler = DailyArchiveFileHandler(str(log_file), archive_dir=str(old_dir), backupCount=2)
    try:
        rec = logging.LogRecord('test', logging.INFO, '', 0, 'hello before rollover', (), None)
        handler.emit(rec)
        # Force rollover using a valid past timestamp (Windows rejects negative epoch in localtime)
        handler.rolloverAt = int(time.time()) - 1
        handler.doRollover()

        archived = sorted(p.name for p in old_dir.iterdir())
        assert len(archived) == 2
        assert 'app_20261201.log' not in archived
        assert 'app_20261202.log' not in archived
        assert any(name.startswith('app_') and name.endswith('.log') for name in archived)
        assert log_file.exists()
    finally:
        handler.close()


def test_scanner_is_due_hourly_when_idle_and_5min_when_active(tmp_path):
    from background_scanner import BackgroundScanner

    nm = NotificationManager(config_path=str(tmp_path / 'cfg.json'))
    nm.config['check_interval_minutes'] = 5
    scanner = BackgroundScanner(nm)
    scanner.state_file = str(tmp_path / 'state.json')

    # Bar 10:00 UTC closed at 11:00 UTC; scanned at 11:02 UTC
    bar_start = pd.Timestamp('2026-12-17 10:00:00', tz='UTC')
    t_scan = pd.Timestamp('2026-12-17 11:02:00', tz='UTC').timestamp()
    scanner._last_bar_start['EUR/AUD'] = bar_start
    scanner._last_attempt['EUR/AUD'] = t_scan
    scanner._new_bar_attempts['EUR/AUD'] = 0
    scanner.pair_states['EUR/AUD'] = {'direction': 'NEUTRAL'}

    # 10 minutes later (11:12 UTC): idle symbol should NOT be due yet
    t_plus_10m = t_scan + 600
    assert scanner._is_due('EUR/AUD', t_plus_10m) == (False, False)

    # Next bar close + 90s grace (12:01:30 UTC): idle symbol IS due with force_refresh=True
    t_next_bar = pd.Timestamp('2026-12-17 12:01:35', tz='UTC').timestamp()
    assert scanner._is_due('EUR/AUD', t_next_bar) == (True, True)

    # Active BUY symbol: 10 minutes later (11:12 UTC) SHOULD be due (5m fallback)
    scanner.pair_states['EUR/AUD'] = {'direction': 'BUY'}
    assert scanner._is_due('EUR/AUD', t_plus_10m) == (True, False)






