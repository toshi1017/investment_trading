"""
Notification Module for FX Trading Assistant
Supports:
1. LINE Messaging API (Official Line Bot push message - Current Standard)
2. LINE Notify (Legacy token-based webhook)
3. Discord Webhook (Alternative instant free notification)

Secrets (tokens / webhook URL) are NEVER stored in notification_config.json.
They are read from environment variables / `.env` (see .env.example).
"""

import hashlib
import json
import os
import threading
import time
from datetime import datetime

import requests

from settings import (ENV_PATH, SECRET_ENV_KEYS, atomic_write_json, get_logger,
                      is_masked, mask_secret)

try:
    from dotenv import set_key
except ImportError:  # pragma: no cover
    set_key = None

logger = get_logger('notifier')

CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'notification_config.json')
DEDUP_HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.notification_history.json')
DEDUP_WINDOW_SECONDS = 300  # Default 5 min window for identical messages

DEFAULT_CONFIG = {
    'enabled': False,
    'channel': 'line_bot',  # 'line_bot', 'line_notify', or 'discord'
    'notify_on_strong_buy': True,
    'notify_on_buy': True,
    'notify_on_strong_sell': True,
    'notify_on_sell': True,
    'notify_on_trade_closed': True,
    'notify_system_alerts': True,   # Data-feed failure / recovery alerts
    'daily_heartbeat': True,        # Daily "still running" message
    'heartbeat_hour': 8,            # JST hour for the daily heartbeat
    'min_confidence': 60,           # Only notify if signal strength >= 60
    'check_interval_minutes': 5     # Fallback scanning interval in minutes
}

SECRET_KEYS = tuple(SECRET_ENV_KEYS.keys())

MAX_SEND_ATTEMPTS = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class NotificationManager:
    def __init__(self, config_path=CONFIG_FILE):
        self.config_path = config_path
        self._lock = threading.RLock()
        self.config = self.load_config()
        self._dedup_cache = self._load_dedup_history()

    # ------------------------------------------------------------------
    # Deduplication protection
    # ------------------------------------------------------------------
    def _load_dedup_history(self) -> dict:
        now = time.time()
        res = {}
        if os.path.exists(DEDUP_HISTORY_FILE):
            try:
                with open(DEDUP_HISTORY_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                # Keep records from last 24h
                res = {k: v for k, v in data.items() if (now - v) < 86400}
            except Exception:
                pass
        return res

    def _save_dedup_history(self):
        try:
            atomic_write_json(DEDUP_HISTORY_FILE, self._dedup_cache)
        except Exception as e:
            logger.debug("Failed to save dedup history: %s", e)

    def is_duplicate(self, dedup_key: str, window_seconds: int = DEDUP_WINDOW_SECONDS) -> bool:
        """
        Check if dedup_key was sent within window_seconds.
        Thread-safe and cross-process safe via memory cache + shared atomic file.
        """
        now = time.time()
        with self._lock:
            # Refresh from file to catch cross-process sends
            file_history = self._load_dedup_history()
            self._dedup_cache.update(file_history)

            last_sent = self._dedup_cache.get(dedup_key)
            if last_sent is not None and (now - last_sent) < window_seconds:
                return True

            self._dedup_cache[dedup_key] = now
            if len(self._dedup_cache) > 200:
                self._dedup_cache = {k: v for k, v in self._dedup_cache.items() if (now - v) < 86400}
            self._save_dedup_history()
            return False

    # ------------------------------------------------------------------
    # Config & secrets
    # ------------------------------------------------------------------
    def load_config(self):
        cfg = DEFAULT_CONFIG.copy()
        file_data = {}
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    file_data = json.load(f)
            except Exception as e:
                logger.error("Error reading notification config: %s", e)

        # Migrate legacy secrets from the JSON file into .env (and strip them from the JSON)
        migrated = False
        for key in SECRET_KEYS:
            legacy_val = (file_data.pop(key, '') or '').strip()
            if legacy_val:
                if not os.getenv(SECRET_ENV_KEYS[key]):
                    self._store_secret(key, legacy_val)
                migrated = True

        cfg.update({k: v for k, v in file_data.items() if k not in SECRET_KEYS})
        if migrated:
            logger.warning("Secrets were moved from notification_config.json to .env")
            self._write_config_file(cfg)
        return cfg

    def _write_config_file(self, cfg: dict):
        atomic_write_json(self.config_path, {k: v for k, v in cfg.items() if k not in SECRET_KEYS})

    def _store_secret(self, key: str, value: str):
        env_name = SECRET_ENV_KEYS[key]
        os.environ[env_name] = value
        if set_key is not None:
            if not os.path.exists(ENV_PATH):
                open(ENV_PATH, 'a', encoding='utf-8').close()
            set_key(ENV_PATH, env_name, value, quote_mode='always')

    def get_secret(self, key: str) -> str:
        return (os.getenv(SECRET_ENV_KEYS[key], '') or '').strip()

    def get_public_config(self) -> dict:
        """Config for the UI: secrets are masked (****abcd)."""
        with self._lock:
            cfg = dict(self.config)
        for key in SECRET_KEYS:
            cfg[key] = mask_secret(self.get_secret(key))
        return cfg

    def save_config(self, new_config: dict):
        try:
            with self._lock:
                for key in SECRET_KEYS:
                    if key in new_config:
                        val = (new_config.get(key) or '').strip()
                        if not is_masked(val):  # masked value = unchanged
                            self._store_secret(key, val)
                plain = {k: v for k, v in new_config.items() if k not in SECRET_KEYS}
                if 'min_confidence' in plain:
                    plain['min_confidence'] = int(plain['min_confidence'])
                if 'check_interval_minutes' in plain:
                    plain['check_interval_minutes'] = max(1, int(plain['check_interval_minutes']))
                self.config.update(plain)
                self._write_config_file(self.config)
            return {'status': 'success'}
        except Exception as e:
            logger.exception("Failed to save notification config")
            return {'status': 'error', 'message': str(e)}

    def resolve_override(self, key: str, value) -> str:
        """For test sends: use the submitted value unless it is empty or masked."""
        if value and not is_masked(str(value)):
            return str(value).strip()
        return self.get_secret(key)

    # ------------------------------------------------------------------
    # Transport (with retry)
    # ------------------------------------------------------------------
    @staticmethod
    def _post_with_retry(url, ok_status, label, **kwargs) -> dict:
        last_msg = ''
        for attempt in range(1, MAX_SEND_ATTEMPTS + 1):
            try:
                res = requests.post(url, timeout=10, **kwargs)
                if res.status_code in ok_status:
                    return {'status': 'success', 'message': f'{label}へ送信しました'}
                last_msg = f'{label}エラー ({res.status_code}): {res.text[:300]}'
                if res.status_code not in RETRYABLE_STATUS:
                    break
            except requests.RequestException as e:
                last_msg = f'通信エラー: {e}'
            if attempt < MAX_SEND_ATTEMPTS:
                time.sleep(2 ** attempt)
        logger.warning(last_msg)
        return {'status': 'error', 'message': last_msg}

    def send_line_messaging_api(self, text: str, token: str = None, user_id: str = None) -> dict:
        """
        Send push message via LINE Messaging API (LINE Official Account)
        POST https://api.line.me/v2/bot/message/push
        """
        token = (token or self.get_secret('line_bot_token')).strip()
        user_id = (user_id or self.get_secret('line_bot_user_id')).strip()
        if not token or not user_id:
            return {'status': 'error', 'message': 'LINE BotのChannel Access TokenまたはUser IDが未設定です'}

        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
        payload = {"to": user_id, "messages": [{"type": "text", "text": text[:4900]}]}
        return self._post_with_retry("https://api.line.me/v2/bot/message/push", {200}, 'LINE',
                                     headers=headers, json=payload)

    def send_line_notify(self, text: str, token: str = None) -> dict:
        """
        Send message via LINE Notify (Legacy)
        """
        token = (token or self.get_secret('line_notify_token')).strip()
        if not token:
            return {'status': 'error', 'message': 'LINE Notifyトークンが未設定です'}
        return self._post_with_retry("https://notify-api.line.me/api/notify", {200}, 'LINE Notify',
                                     headers={"Authorization": f"Bearer {token}"}, data={"message": text})

    def send_discord(self, text: str, webhook_url: str = None) -> dict:
        """
        Send message via Discord Webhook
        """
        webhook_url = (webhook_url or self.get_secret('discord_webhook_url')).strip()
        if not webhook_url:
            return {'status': 'error', 'message': 'Discord Webhook URLが未設定です'}
        return self._post_with_retry(webhook_url, {200, 204}, 'Discord', json={"content": text[:1900]})

    def send_text(self, text: str, dedup_key: str = None, dedup_window: int = DEDUP_WINDOW_SECONDS) -> dict:
        """
        Send raw text using configured channel with automatic deduplication protection.
        """
        key = dedup_key or hashlib.sha256(text.strip().encode('utf-8')).hexdigest()
        if self.is_duplicate(key, window_seconds=dedup_window):
            logger.warning("[DEDUP] 重複通知を防止しました (送信スキップ): key=%s", key)
            return {'status': 'skipped', 'message': '重複通知を防止しました（短時間での同一内容送信をスキップ）'}

        channel = self.config.get('channel', 'line_bot')
        if channel == 'line_bot':
            return self.send_line_messaging_api(text)
        elif channel == 'line_notify':
            return self.send_line_notify(text)
        elif channel == 'discord':
            return self.send_discord(text)
        return {'status': 'error', 'message': f'Unknown channel: {channel}'}

    # ------------------------------------------------------------------
    # Message formatting
    # ------------------------------------------------------------------
    def format_signal_message(self, sig: dict) -> str:
        """
        Format a clear, actionable signal notification for smartphone reading
        """
        plan = sig.get('trade_plan', {})
        action_jp = sig.get('action_jp', 'シグナル')
        conf = sig.get('confidence', 0)
        sym = sig.get('symbol', '')
        name = sig.get('name', '')
        price = sig.get('current_price', 0)
        reasons = sig.get('reasons', [])
        asset_type = sig.get('asset_type') or ('crypto' if 'USDT' in sym else 'forex')
        bar_time = sig.get('bar_time', '')

        reasons_text = "\n".join([f"・{r}" for r in reasons[:5]])
        side_str = "【買い (新規発注)】" if "BUY" in sig.get('action', '') else "【売り (新規発注)】"
        rr_text = plan.get('risk_reward_ratio', '1 : 1.5')
        sl_dist = plan.get('sl_distance_display') or f"{plan.get('sl_pips', 0)}p"
        tp_dist = plan.get('tp_distance_display') or f"{plan.get('tp_pips', 0)}p"
        loss = int(plan.get('estimated_loss_jpy', 0))
        profit = int(plan.get('estimated_profit_jpy', 0))
        margin = int(plan.get('required_margin_jpy', 0))
        jpy_rate = plan.get('jpy_rate')
        rate_note = f"（換算レート {jpy_rate}円）" if jpy_rate and jpy_rate != 1.0 else ""
        warnings = plan.get('risk_warnings') or []
        warn_text = ("\n⚠️ " + "\n⚠️ ".join(warnings) + "\n") if warnings else ""

        if asset_type == 'crypto':
            header = "🪙【暗号資産 売買シグナル検知】"
            price_text = f"{price} USDT"
            guide = "▼ 暗号資産 手動発注ガイド"
            sl_label, tp_label = "損切り(SL)", "利確(TP)"
            units_text = plan.get('units_display', f"{plan.get('recommended_units')}")
            lev_text = f"レバ {plan.get('leverage', 2)}倍"
            footer = "※取引所（GMOコイン、Bitbank、Bybit等）で発注できます"
        elif asset_type == 'cfd':
            header = "📈【CFD 売買シグナル検知】"
            price_text = f"{price} USD"
            guide = "▼ CFD 手動発注ガイド"
            sl_label, tp_label = "損切り(SL/逆指値)", "利確(TP/指値)"
            units_text = plan.get('units_display', f"{plan.get('recommended_units')} {plan.get('unit_name', '枚')}")
            lev_text = f"レバ {plan.get('leverage', 10)}倍"
            footer = "※国内CFD口座（GMOクリック証券、DMM CFD等）で発注できます。1枚あたりの数量は業者ごとに異なるため確認してください"
        else:
            header = "🛡️【FX 売買シグナル検知】"
            price_text = f"{price}"
            guide = "▼ 国内FX 手動発注ガイド"
            sl_label, tp_label = "損切り(SL/逆指値)", "利確(TP/指値)"
            units_text = f"{plan.get('recommended_units', 1000):,} 通貨 ({plan.get('recommended_lots', 0.01)} Lot)"
            lev_text = f"実効レバ {plan.get('effective_leverage', 0)}倍"
            footer = "※国内FXアプリで上記数値を入力して発注できます"

        msg = f"""
{header}
━━━━━━━━━━━━━━━
銘柄: {sym} ({name})
判定: {action_jp} (シグナル強度: {conf})
現在レート: {price_text}
確定足: {bar_time} (JST)

{guide}（資金10万円モデル）
・売買区分: {side_str}
・推奨数量: {units_text}
・{sl_label}: {plan.get('stop_loss', 0)} (-{sl_dist} / 想定損失 -¥{loss:,})
・{tp_label}: {plan.get('take_profit', 0)} (+{tp_dist} / 想定利益 +¥{profit:,})
・リスクリワード: {rr_text}
・必要証拠金目安: ¥{margin:,} ({lev_text}){rate_note}
{warn_text}
▼ 判定根拠:
{reasons_text}
━━━━━━━━━━━━━━━
{footer}
""".strip()
        return msg

    def format_trade_closed_message(self, record: dict) -> str:
        """
        Format a trade closed notification (SL/TP)
        """
        pnl = record.get('pnl_jpy', 0)
        pnl_sign = "+" if pnl >= 0 else "-"
        sym = record.get('symbol', '')
        asset_type = record.get('asset_type') or ('crypto' if 'USDT' in sym else 'forex')
        header = {
            'crypto': "🪙【暗号資産 決済通知 (利確/損切り)】",
            'cfd': "📈【CFD 決済通知 (利確/損切り)】",
        }.get(asset_type, "🔔【FX決済通知 (利確/損切り)】")
        units_disp = record.get('units_display') or record.get('lots_display') or f"{record.get('units', 0)}"

        return f"""
{header}
━━━━━━━━━━━━━━━
銘柄: {sym} ({record.get('side')})
数量: {units_disp}
建値: {record.get('entry_price')} ➜ 決済: {record.get('exit_price')}
損益: {pnl_sign}¥{abs(pnl):,}
決済理由: {record.get('reason')}
━━━━━━━━━━━━━━━
""".strip()

    # ------------------------------------------------------------------
    # High level
    # ------------------------------------------------------------------
    def notify_signal(self, sig: dict) -> dict:
        """
        Check if notification should be sent based on settings, then send
        """
        if not self.config.get('enabled', False):
            return {'status': 'skipped', 'message': '通知が無効化されています'}

        action = sig.get('action', '')
        conf = sig.get('confidence', 0)
        min_conf = self.config.get('min_confidence', 60)
        if conf < min_conf:
            return {'status': 'skipped', 'message': f'シグナル強度不足 ({conf} < {min_conf})'}

        flag = {
            'STRONG_BUY': 'notify_on_strong_buy',
            'BUY': 'notify_on_buy',
            'STRONG_SELL': 'notify_on_strong_sell',
            'SELL': 'notify_on_sell',
        }.get(action)
        if not flag or not self.config.get(flag, True):
            return {'status': 'skipped', 'message': '通知条件に合致しませんでした'}

        sym = sig.get('symbol', '')
        bar = sig.get('bar_time', '')
        dedup_key = f"SIGNAL:{sym}:{action}:{bar}" if bar else f"SIGNAL:{sym}:{action}"
        return self.send_text(self.format_signal_message(sig), dedup_key=dedup_key, dedup_window=1800)

    def notify_trade_closed(self, record: dict) -> dict:
        if not self.config.get('enabled', False) or not self.config.get('notify_on_trade_closed', True):
            return {'status': 'skipped'}
        pos_id = record.get('id', '')
        sym = record.get('symbol', '')
        exit_p = record.get('exit_price', '')
        dedup_key = f"CLOSED:{pos_id}:{sym}:{exit_p}"
        return self.send_text(self.format_trade_closed_message(record), dedup_key=dedup_key, dedup_window=1800)

    def format_signal_reached_message(self, data: dict) -> str:
        """
        Format a notification when a previously alerted signal hits its target TP or SL
        (for manual traders tracking).
        """
        sym = data.get('symbol', '')
        name = data.get('name', sym)
        side = data.get('side', 'BUY')
        side_jp = '買い' if side == 'BUY' else '売り'
        exit_type = data.get('reason_type')  # 'TP' or 'SL'
        entry_price = data.get('entry_price', 0)
        exit_price = data.get('exit_price', 0)
        pnl_pips = data.get('pnl_pips', 0.0)
        pnl_jpy = data.get('pnl_jpy', 0)
        bar_time = data.get('bar_time', '')

        if exit_type == 'TP':
            header = f"🎉【目標利確(TP)到達通知】 {sym}"
            badge = "【利確ターゲット達成！】"
            pnl_sign = "+"
            guidance = "※設定していた指値(TP)の約定、または成行での利益確定をご確認ください。"
        else:
            header = f"🛑【損切り(SL)到達通知】 {sym}"
            badge = "【ストップロス到達】"
            pnl_sign = "-"
            guidance = "※設定していた逆指値(SL)の約定、または成行での損切り手仕舞いをご確認ください。"

        return f"""
{header}
━━━━━━━━━━━━━━━
{badge}
銘柄: {sym} ({name}・{side_jp}シグナル)
確定足: {bar_time} (JST)

・建値目安: {entry_price} ➜ 決済レート: {exit_price}
・獲得幅: {pnl_sign}{abs(pnl_pips):.1f} pips
・想定損益: {pnl_sign}¥{abs(pnl_jpy):,}（10万円モデル）
━━━━━━━━━━━━━━━
{guidance}
""".strip()

    def notify_signal_reached(self, data: dict) -> dict:
        """Send signal TP/SL reached notification"""
        if not self.config.get('enabled', False) or not self.config.get('notify_on_trade_closed', True):
            return {'status': 'skipped', 'message': '決済通知が無効化されています'}
        sym = data.get('symbol', '')
        reason = data.get('reason_type', '')
        bar = data.get('bar_time', '')
        dedup_key = f"REACHED:{sym}:{reason}:{bar}" if bar else f"REACHED:{sym}:{reason}"
        msg = self.format_signal_reached_message(data)
        return self.send_text(msg, dedup_key=dedup_key, dedup_window=1800)

    def format_early_exit_message(self, data: dict) -> str:
        """
        Format an early exit alert (early TP or early SL/trend invalidation)
        """
        exit_type = data.get('type')  # 'EARLY_TP' or 'EARLY_SL'
        sym = data.get('symbol', '')
        name = data.get('name', sym)
        side = data.get('side', 'BUY')
        side_jp = '買い' if side == 'BUY' else '売り'
        price = data.get('price', 0)
        entry_price = data.get('entry_price')
        pnl_jpy = data.get('pnl_jpy')
        reason = data.get('reason', '')
        action_text = data.get('action_text', '')
        bar_time = data.get('bar_time', '')

        if exit_type == 'EARLY_TP':
            header = f"🔔【利確・手仕舞い推奨アラート】 {sym}"
            badge = "【利益確定 推奨局面】"
        else:
            header = f"⚠️【早期撤退・損切り警報】 {sym}"
            badge = "【シナリオ崩壊・トレンド逆転】"

        pnl_line = ""
        if pnl_jpy is not None:
            pnl_sign = "+" if pnl_jpy >= 0 else "-"
            pnl_line = f"\n推定損益: {pnl_sign}¥{abs(pnl_jpy):,} (建値: {entry_price} ➜ 現在: {price})"
        elif entry_price is not None:
            pnl_line = f"\n建値: {entry_price} ➜ 現在レート: {price}"
        else:
            pnl_line = f"\n現在レート: {price}"

        return f"""
{header}
━━━━━━━━━━━━━━━
{badge}
銘柄: {sym} ({name}・{side_jp}ポジション)
確定足: {bar_time} (JST){pnl_line}

▼ 発生状況:
{reason}

▼ 推奨アクション:
{action_text}
━━━━━━━━━━━━━━━
※相場急変に備え、手動での決済または逆指値(SL)の建値移動をご検討ください
""".strip()

    def notify_early_exit(self, data: dict) -> dict:
        """Send early exit alert via LINE / Discord"""
        if not self.config.get('enabled', False) or not self.config.get('notify_on_early_exit', True):
            return {'status': 'skipped', 'message': '早期手仕舞い通知が無効化されています'}
        sym = data.get('symbol', '')
        exit_type = data.get('type', '')
        bar = data.get('bar_time', '')
        dedup_key = f"EARLY_EXIT:{sym}:{exit_type}:{bar}" if bar else f"EARLY_EXIT:{sym}:{exit_type}"
        msg = self.format_early_exit_message(data)
        return self.send_text(msg, dedup_key=dedup_key, dedup_window=1800)

    def notify_system(self, text: str) -> dict:
        """System / health messages (data-feed failure, recovery, daily heartbeat)."""
        if not self.config.get('enabled', False) or not self.config.get('notify_system_alerts', True):
            return {'status': 'skipped'}
        stamp = datetime.now().strftime('%Y-%m-%d %H:%M')
        dedup_key = f"SYS:{hashlib.sha256(text.strip().encode('utf-8')).hexdigest()}"
        return self.send_text(f"🛠️【SMART SHIELD システム通知】\n{text}\n({stamp})",
                              dedup_key=dedup_key, dedup_window=600)
