"""
Paper Trading Portfolio Manager
- Tracks virtual account balance (Default: 100,000 JPY)
- Manages open positions (BUY/SELL)
- Automatic Take Profit / Stop Loss evaluation based on live prices AND bar High/Low
  (checked by the background scanner, so it works even when the browser is closed)
- Trade history persistence (atomic writes, thread-safe)
"""

import json
import os
import threading
import uuid
from datetime import datetime

import pandas as pd

from settings import atomic_write_json, get_logger
from trading_engine import JST, SUPPORTED_PAIRS, get_jpy_rate

logger = get_logger('portfolio')

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'portfolio_data.json')
INITIAL_BALANCE = 100000.0


def _units_display(pair_info: dict, units: float) -> tuple:
    asset_type = pair_info.get('asset_type', 'forex')
    unit_name = pair_info.get('unit_name', '通貨')
    if asset_type == 'forex':
        return f"{round(units / 100000.0, 3)} Lot", f"{int(units):,} 通貨"
    return f"{units} {unit_name}", f"{units} {unit_name}"


class PaperPortfolio:
    def __init__(self, filepath=DATA_FILE):
        self.filepath = filepath
        self._lock = threading.RLock()
        self.load()

    def load(self):
        with self._lock:
            if os.path.exists(self.filepath):
                try:
                    with open(self.filepath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    self.balance = float(data.get('balance', INITIAL_BALANCE))
                    self.initial_balance = float(data.get('initial_balance', INITIAL_BALANCE))
                    self.positions = data.get('positions', [])
                    self.history = data.get('history', [])
                    return
                except Exception as e:
                    logger.error("Error loading portfolio data: %s", e)

            # Defaults
            self.balance = INITIAL_BALANCE
            self.initial_balance = INITIAL_BALANCE
            self.positions = []
            self.history = []
            self.save()

    def save(self):
        with self._lock:
            atomic_write_json(self.filepath, {
                'balance': self.balance,
                'initial_balance': self.initial_balance,
                'positions': self.positions,
                'history': self.history,
                'updated_at': datetime.now().isoformat()
            })

    def reset_account(self, balance=INITIAL_BALANCE):
        with self._lock:
            self.balance = float(balance)
            self.initial_balance = float(balance)
            self.positions = []
            self.history = []
            self.save()
            return {'status': 'success', 'balance': self.balance}

    def open_position(self, symbol: str, side: str, entry_price: float, units: float, sl: float, tp: float, note: str = ""):
        pair_info = SUPPORTED_PAIRS.get(symbol)
        if not pair_info:
            return {'error': f'Unsupported symbol {symbol}'}

        quote_curr = pair_info.get('quote_currency', 'JPY')
        asset_type = pair_info.get('asset_type', 'forex')
        leverage = pair_info.get('leverage', 25.0)
        decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
        jpy_rate = get_jpy_rate(quote_curr)

        units = float(units)
        if units <= 0:
            return {'error': '数量が不正です'}
        side = side.upper()
        if side not in ('BUY', 'SELL'):
            return {'error': '売買区分が不正です'}
        margin = (units * entry_price * jpy_rate) / leverage

        with self._lock:
            used_margin = sum(p['margin'] for p in self.positions)
            free_margin = self.balance - used_margin
            if margin > free_margin:
                return {'error': f'余力証拠金不足です（必要: ¥{int(margin):,} / 有効余力: ¥{int(free_margin):,}）'}

            lots_str, units_str = _units_display(pair_info, units)
            pos = {
                'id': str(uuid.uuid4())[:8],
                'symbol': symbol,
                'asset_type': asset_type,
                'side': side,
                'entry_time': datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S'),
                'entry_price': round(entry_price, decimals),
                'units': units,
                'lots': round(units / 100000.0, 3) if asset_type == 'forex' else units,
                'lots_display': lots_str,
                'units_display': units_str,
                'margin': round(margin, 1),
                'stop_loss': round(sl, decimals),
                'take_profit': round(tp, decimals),
                'note': note
            }
            self.positions.append(pos)
            self.save()
        return {'status': 'success', 'position': pos}

    def close_position(self, pos_id: str, exit_price: float, reason: str = "手動決済"):
        with self._lock:
            pos = next((p for p in self.positions if p['id'] == pos_id), None)
            if not pos:
                return {'error': 'ポジションが見つかりません'}

            pair_info = SUPPORTED_PAIRS.get(pos['symbol'], {})
            quote_curr = pair_info.get('quote_currency', 'JPY')
            decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
            jpy_rate = get_jpy_rate(quote_curr)

            entry_p = pos['entry_price']
            diff = (exit_price - entry_p) if pos['side'] == 'BUY' else (entry_p - exit_price)
            pnl = round(diff * pos['units'] * jpy_rate, 1)
            self.balance += pnl

            record = {
                'id': pos['id'],
                'symbol': pos['symbol'],
                'asset_type': pos.get('asset_type', 'forex'),
                'side': pos['side'],
                'entry_time': pos['entry_time'],
                'exit_time': datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S'),
                'entry_price': pos['entry_price'],
                'exit_price': round(exit_price, decimals),
                'units': pos['units'],
                'lots': pos.get('lots', 0),
                'lots_display': pos.get('lots_display', ''),
                'units_display': pos.get('units_display', ''),
                'margin': pos['margin'],
                'pnl_jpy': pnl,
                'reason': reason
            }

            self.positions = [p for p in self.positions if p['id'] != pos_id]
            self.history.insert(0, record)
            self.save()
        return {'status': 'success', 'record': record}

    @staticmethod
    def _hit_level(side: str, sl: float, tp: float, low: float, high: float):
        """Return (exit_price, reason) if SL/TP touched. SL wins when both are touched (conservative)."""
        if side == 'BUY':
            if low <= sl:
                return sl, 'STOP_LOSS (損切り)'
            if high >= tp:
                return tp, 'TAKE_PROFIT (利確)'
        else:
            if high >= sl:
                return sl, 'STOP_LOSS (損切り)'
            if low <= tp:
                return tp, 'TAKE_PROFIT (利確)'
        return None, None

    def check_exits_with_bars(self, bars_by_symbol: dict) -> list:
        """
        Evaluate SL/TP using the High/Low of every bar that STARTED after the entry
        (so wicks are not missed while the browser is closed). Exit at the SL/TP level.
        bars_by_symbol: {'EUR/USD': DataFrame(index=tz-aware timestamps, columns High/Low/Close)}
        """
        auto_closed = []
        with self._lock:
            for pos in list(self.positions):
                df = bars_by_symbol.get(pos['symbol'])
                if df is None or df.empty:
                    continue
                try:
                    entry_ts = pd.Timestamp(pos['entry_time'])
                    if entry_ts.tzinfo is None:
                        entry_ts = entry_ts.tz_localize(JST)
                    idx = df.index if df.index.tz is not None else df.index.tz_localize('UTC')
                    after = df[idx >= entry_ts]
                except Exception as e:
                    logger.warning("Exit check failed for %s: %s", pos['id'], e)
                    continue
                for _, bar in after.iterrows():
                    price, reason = self._hit_level(pos['side'], pos['stop_loss'], pos['take_profit'],
                                                    float(bar['Low']), float(bar['High']))
                    if price is not None:
                        res = self.close_position(pos['id'], price, reason=reason)
                        if 'record' in res:
                            auto_closed.append(res['record'])
                        break
        return auto_closed

    def update_positions_with_market_prices(self, current_prices: dict):
        """
        Check Stop Loss & Take Profit against current market prices and update unrealized PnL.
        current_prices format: {'EUR/USD': 1.0825, ...}
        """
        auto_closed = []
        with self._lock:
            for pos in list(self.positions):
                price = current_prices.get(pos['symbol'])
                if price is None:
                    continue
                exit_level, reason = self._hit_level(pos['side'], pos['stop_loss'], pos['take_profit'], price, price)
                if exit_level is not None:
                    # Fill at the live price (a gap through the level is filled at the worse price)
                    res = self.close_position(pos['id'], price, reason=reason)
                    if 'record' in res:
                        auto_closed.append(res['record'])

            # Compute unrealized PnL and account summary
            unrealized_pnl = 0.0
            used_margin = 0.0
            enriched_positions = []

            for pos in self.positions:
                symbol = pos['symbol']
                price = current_prices.get(symbol, pos['entry_price'])
                pair_info = SUPPORTED_PAIRS.get(symbol, {})
                quote_curr = pair_info.get('quote_currency', 'JPY')
                decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
                jpy_rate = get_jpy_rate(quote_curr)

                entry_p = pos['entry_price']
                diff = (price - entry_p) if pos['side'] == 'BUY' else (entry_p - price)
                pos_pnl = round(diff * pos['units'] * jpy_rate, 1)

                unrealized_pnl += pos_pnl
                used_margin += pos['margin']

                enriched_pos = dict(pos)
                enriched_pos['current_price'] = round(price, decimals)
                enriched_pos['unrealized_pnl_jpy'] = pos_pnl
                enriched_pos['pnl_pct'] = round((pos_pnl / pos['margin']) * 100, 2) if pos['margin'] > 0 else 0.0
                enriched_positions.append(enriched_pos)

            equity = round(self.balance + unrealized_pnl, 1)
            margin_level = round((equity / used_margin) * 100, 1) if used_margin > 0 else 9999.0
            free_margin = round(equity - used_margin, 1)

            # Performance summary
            total_closed = len(self.history)
            wins = [h for h in self.history if h['pnl_jpy'] > 0]
            losses = [h for h in self.history if h['pnl_jpy'] < 0]
            win_rate = round(len(wins) / total_closed * 100, 1) if total_closed > 0 else 0.0
            total_profit = sum(h['pnl_jpy'] for h in wins)
            total_loss = abs(sum(h['pnl_jpy'] for h in losses))
            profit_factor = round(total_profit / total_loss, 2) if total_loss > 0 else (999.0 if total_profit > 0 else 0.0)

            return {
                'balance': round(self.balance, 1),
                'equity': equity,
                'unrealized_pnl': round(unrealized_pnl, 1),
                'used_margin': round(used_margin, 1),
                'free_margin': free_margin,
                'margin_level_pct': margin_level,
                'positions': enriched_positions,
                'auto_closed': auto_closed,
                'history': list(self.history),
                'stats': {
                    'total_trades': total_closed,
                    'win_rate': win_rate,
                    'profit_factor': profit_factor,
                    'total_profit_jpy': round(total_profit, 1),
                    'total_loss_jpy': round(total_loss, 1),
                    'net_profit_jpy': round(self.balance - self.initial_balance, 1)
                }
            }
