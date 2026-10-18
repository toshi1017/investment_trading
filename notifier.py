"""
Notification Module for FX Trading Assistant
Supports:
1. LINE Messaging API (Official Line Bot push message - Current Standard)
2. LINE Notify (Legacy token-based webhook)
3. Discord Webhook (Alternative instant free notification)
"""

import os
import json
import requests
from datetime import datetime

CONFIG_FILE = os.path.join(os.path.dirname(__file__), 'notification_config.json')

DEFAULT_CONFIG = {
    'enabled': False,
    'channel': 'line_bot',  # 'line_bot', 'line_notify', or 'discord'
    'line_bot_token': '',    # Channel Access Token (long-lived)
    'line_bot_user_id': '',  # Your User ID (Uxxxxxxxx...)
    'line_notify_token': '', # Line Notify personal token
    'discord_webhook_url': '',
    'notify_on_strong_buy': True,
    'notify_on_buy': True,
    'notify_on_strong_sell': True,
    'notify_on_sell': True,
    'notify_on_trade_closed': True,
    'min_confidence': 60,    # Only notify if safety score >= 60%
    'check_interval_minutes': 5 # Scanning interval in minutes
}

class NotificationManager:
    def __init__(self, config_path=CONFIG_FILE):
        self.config_path = config_path
        self.config = self.load_config()

    def load_config(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    cfg = DEFAULT_CONFIG.copy()
                    cfg.update(data)
                    return cfg
            except Exception as e:
                print(f"Error reading notification config: {e}")
        return DEFAULT_CONFIG.copy()

    def save_config(self, new_config: dict):
        self.config.update(new_config)
        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
            return {'status': 'success'}
        except Exception as e:
            return {'status': 'error', 'message': str(e)}

    def send_line_messaging_api(self, text: str) -> dict:
        """
        Send push message via LINE Messaging API (LINE Official Account)
        POST https://api.line.me/v2/bot/message/push
        """
        token = self.config.get('line_bot_token', '').strip()
        user_id = self.config.get('line_bot_user_id', '').strip()

        if not token or not user_id:
            return {'status': 'error', 'message': 'LINE BotのChannel Access TokenまたはUser IDが未設定です'}

        url = "https://api.line.me/v2/bot/message/push"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}"
        }
        payload = {
            "to": user_id,
            "messages": [
                {
                    "type": "text",
                    "text": text
                }
            ]
        }

        try:
            res = requests.post(url, headers=headers, json=payload, timeout=10)
            if res.status_code == 200:
                return {'status': 'success', 'message': 'LINEへのプッシュ通知を送信しました'}
            else:
                return {'status': 'error', 'message': f'LINE APIエラー ({res.status_code}): {res.text}'}
        except Exception as e:
            return {'status': 'error', 'message': f'通信エラー: {str(e)}'}

    def send_line_notify(self, text: str) -> dict:
        """
        Send message via LINE Notify (Legacy)
        """
        token = self.config.get('line_notify_token', '').strip()
        if not token:
            return {'status': 'error', 'message': 'LINE Notifyトークンが未設定です'}

        url = "https://notify-api.line.me/api/notify"
        headers = {"Authorization": f"Bearer {token}"}
        payload = {"message": text}

        try:
            res = requests.post(url, headers=headers, data=payload, timeout=10)
            if res.status_code == 200:
                return {'status': 'success', 'message': 'LINE Notifyへ送信しました'}
            else:
                return {'status': 'error', 'message': f'LINE Notifyエラー ({res.status_code}): {res.text}'}
        except Exception as e:
            return {'status': 'error', 'message': f'通信エラー: {str(e)}'}

    def send_discord(self, text: str) -> dict:
        """
        Send message via Discord Webhook
        """
        webhook_url = self.config.get('discord_webhook_url', '').strip()
        if not webhook_url:
            return {'status': 'error', 'message': 'Discord Webhook URLが未設定です'}

        payload = {"content": text}
        try:
            res = requests.post(webhook_url, json=payload, timeout=10)
            if res.status_code in [200, 204]:
                return {'status': 'success', 'message': 'Discordへ送信しました'}
            else:
                return {'status': 'error', 'message': f'Discordエラー ({res.status_code}): {res.text}'}
        except Exception as e:
            return {'status': 'error', 'message': f'通信エラー: {str(e)}'}

    def send_text(self, text: str) -> dict:
        """
        Send raw text using configured channel
        """
        channel = self.config.get('channel', 'line_bot')
        if channel == 'line_bot':
            return self.send_line_messaging_api(text)
        elif channel == 'line_notify':
            return self.send_line_notify(text)
        elif channel == 'discord':
            return self.send_discord(text)
        else:
            return {'status': 'error', 'message': f'Unknown channel: {channel}'}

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
        is_crypto = (sig.get('asset_type') == 'crypto' or 'USDT' in sym)
        is_cfd = (sig.get('asset_type') == 'cfd')

        reasons_text = "\n".join([f"・{r}" for r in reasons[:4]])
        side_str = "【買い (新規発注)】" if "BUY" in sig.get('action', '') else "【売り (新規発注)】"

        if is_crypto:
            units_text = plan.get('units_display', f"{plan.get('recommended_units')} Token")
            msg = f"""
🪙【暗号資産 低リスク売買シグナル検知】
━━━━━━━━━━━━━━━
銘柄: {sym} ({name})
判定: {action_jp} (安全度: {conf}%)
現在レート: {price} USDT

▼ 暗号資産 手動発注ガイド（資金10万円モデル）
・売買区分: {side_str}
・推奨数量: {units_text}
・損切り(SL): {plan.get('stop_loss', 0)} USDT (-{plan.get('sl_pips', 0)} USDT / 想定損失 -¥{int(plan.get('estimated_loss_jpy', 0)):,})
・利確(TP): {plan.get('take_profit', 0)} USDT (+{plan.get('tp_pips', 0)} USDT / 想定利益 +¥{int(plan.get('estimated_profit_jpy', 0)):,})
・リスクリワード: 1 : 1.8
・必要証拠金目安: ¥{int(plan.get('required_margin_jpy', 0)):,} (レバ {plan.get('leverage', 2)}倍)

▼ 判定根拠:
{reasons_text}
━━━━━━━━━━━━━━━
※取引所（GMOコイン、Bitbank、Bybit等）で発注できます
""".strip()
        elif is_cfd:
            units_text = plan.get('units_display', f"{plan.get('recommended_units')} {plan.get('unit_name', '枚')}")
            quote_suffix = " USD"
            msg = f"""
📈【CFD 低リスク売買シグナル検知】
━━━━━━━━━━━━━━━
銘柄: {sym} ({name})
判定: {action_jp} (安全度: {conf}%)
現在レート: {price}{quote_suffix}

▼ CFD 手動発注ガイド（資金10万円モデル）
・売買区分: {side_str}
・推奨数量: {units_text}
・損切り(SL/逆指値): {plan.get('stop_loss', 0)} (-{plan.get('sl_pips', 0)}p / 想定損失 -¥{int(plan.get('estimated_loss_jpy', 0)):,})
・利確(TP/指値): {plan.get('take_profit', 0)} (+{plan.get('tp_pips', 0)}p / 想定利益 +¥{int(plan.get('estimated_profit_jpy', 0)):,})
・リスクリワード: {plan.get('risk_reward_ratio', '1 : 1.5')}
・必要証拠金目安: ¥{int(plan.get('required_margin_jpy', 0)):,} (レバ {plan.get('leverage', 10)}倍)

▼ 判定根拠:
{reasons_text}
━━━━━━━━━━━━━━━
※国内CFD口座（GMOクリック証券、DMM CFD等）で発注できます
""".strip()
        else:
            msg = f"""
🛡️【FX低リスク売買シグナル検知】
━━━━━━━━━━━━━━━
銘柄: {sym} ({name})
判定: {action_jp} (安全度: {conf}%)
現在レート: {price}

▼ 国内FX 手動発注ガイド（資金10万円モデル）
・売買区分: {side_str}
・推奨数量: {plan.get('recommended_units', 1000):,} 通貨 ({plan.get('recommended_lots', 0.01)} Lot)
・損切り(SL/逆指値): {plan.get('stop_loss', 0)} (-{plan.get('sl_pips', 0)}p / 想定損失 -¥{int(plan.get('estimated_loss_jpy', 0)):,})
・利確(TP/指値): {plan.get('take_profit', 0)} (+{plan.get('tp_pips', 0)}p / 想定利益 +¥{int(plan.get('estimated_profit_jpy', 0)):,})
・リスクリワード: 1 : 1.8
・必要証拠金目安: ¥{int(plan.get('required_margin_jpy', 0)):,} (実効レバ {plan.get('effective_leverage', 0)}倍)

▼ 判定根拠:
{reasons_text}
━━━━━━━━━━━━━━━
※国内FXアプリで上記数値を入力して発注できます
""".strip()
        return msg

    def format_trade_closed_message(self, record: dict) -> str:
        """
        Format a trade closed notification (SL/TP)
        """
        pnl = record.get('pnl_jpy', 0)
        pnl_sign = "+" if pnl >= 0 else ""
        sym = record.get('symbol', '')
        is_crypto = (record.get('asset_type') == 'crypto' or 'USDT' in sym)
        is_cfd = (record.get('asset_type') == 'cfd')
        if is_crypto:
            header = "🪙【暗号資産 決済通知 (利確/損切り)】"
        elif is_cfd:
            header = "📈【CFD 決済通知 (利確/損切り)】"
        else:
            header = "🔔【FX決済通知 (利確/損切り)】"
        units_disp = record.get('lots_display') or (f"{record.get('units')} Token" if is_crypto else f"{record.get('units', 0):,} 通貨")

        msg = f"""
{header}
━━━━━━━━━━━━━━━
銘柄: {sym} ({record.get('side')})
数量: {units_disp}
建値: {record.get('entry_price')} ➜ 決済: {record.get('exit_price')}
損益: {pnl_sign}¥{pnl:,}
決済理由: {record.get('reason')}
━━━━━━━━━━━━━━━
""".strip()
        return msg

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
            return {'status': 'skipped', 'message': f'信頼度不足 ({conf}% < {min_conf}%)'}

        should_send = False
        if action == 'STRONG_BUY' and self.config.get('notify_on_strong_buy', True):
            should_send = True
        elif action == 'BUY' and self.config.get('notify_on_buy', True):
            should_send = True
        elif action == 'STRONG_SELL' and self.config.get('notify_on_strong_sell', True):
            should_send = True
        elif action == 'SELL' and self.config.get('notify_on_sell', True):
            should_send = True

        if not should_send:
            return {'status': 'skipped', 'message': '通知条件に合致しませんでした'}

        text = self.format_signal_message(sig)
        return self.send_text(text)

    def notify_trade_closed(self, record: dict) -> dict:
        if not self.config.get('enabled', False) or not self.config.get('notify_on_trade_closed', True):
            return {'status': 'skipped'}
        text = self.format_trade_closed_message(record)
        return self.send_text(text)
