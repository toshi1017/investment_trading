"""
Paper Trading Portfolio Manager
- Tracks virtual account balance (Default: 100,000 JPY)
- Manages open positions (BUY/SELL)
- Automatic Take Profit / Stop Loss evaluation based on live prices
- Trade history persistence
"""

import json
import os
import uuid
from datetime import datetime
from trading_engine import SUPPORTED_PAIRS

DATA_FILE = os.path.join(os.path.dirname(__file__), 'portfolio_data.json')
INITIAL_BALANCE = 100000.0

class PaperPortfolio:
    def __init__(self, filepath=DATA_FILE):
        self.filepath = filepath
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.balance = float(data.get('balance', INITIAL_BALANCE))
                    self.positions = data.get('positions', [])
                    self.history = data.get('history', [])
                    return
            except Exception as e:
                print(f"Error loading portfolio data: {e}")

        # Defaults
        self.balance = INITIAL_BALANCE
        self.positions = []
        self.history = []
        self.save()

    def save(self):
        data = {
            'balance': self.balance,
            'positions': self.positions,
            'history': self.history,
            'updated_at': datetime.now().isoformat()
        }
        with open(self.filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def reset_account(self, balance=INITIAL_BALANCE):
        self.balance = balance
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
        unit_name = pair_info.get('unit_name', '通貨')

        if quote_curr == 'JPY':
            pip_conv = 1.0
        elif quote_curr == 'CAD':
            pip_conv = 110.0
        elif quote_curr in ['USD', 'USDT']:
            pip_conv = 150.0
        else:
            pip_conv = 150.0

        units = float(units)
        margin = (units * entry_price * pip_conv) / leverage

        # Check balance
        used_margin = sum(p['margin'] for p in self.positions)
        free_margin = self.balance - used_margin
        if margin > free_margin:
            return {'error': f'余力証拠金不足です（必要: ¥{int(margin):,} / 有効余力: ¥{int(free_margin):,}）'}

        pos_id = str(uuid.uuid4())[:8]
        lots_str = f"{units} {unit_name}" if asset_type == 'crypto' else f"{round(units / 100000.0, 3)} Lot"
        units_str = f"{units} {unit_name}" if asset_type == 'crypto' else f"{int(units):,} 通貨"

        pos = {
            'id': pos_id,
            'symbol': symbol,
            'asset_type': asset_type,
            'side': side.upper(),  # 'BUY' or 'SELL'
            'entry_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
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
        pos = next((p for p in self.positions if p['id'] == pos_id), None)
        if not pos:
            return {'error': 'ポジションが見つかりません'}

        symbol = pos['symbol']
        pair_info = SUPPORTED_PAIRS.get(symbol, {})
        quote_curr = pair_info.get('quote_currency', 'JPY')
        decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
        
        if quote_curr == 'JPY':
            pip_conv = 1.0
        elif quote_curr == 'CAD':
            pip_conv = 110.0
        elif quote_curr in ['USD', 'USDT']:
            pip_conv = 150.0
        else:
            pip_conv = 150.0

        entry_p = pos['entry_price']
        units = pos['units']
        side = pos['side']

        diff = (exit_price - entry_p) if side == 'BUY' else (entry_p - exit_price)
        pnl = round(diff * units * pip_conv, 1)
        self.balance += pnl

        record = {
            'id': pos['id'],
            'symbol': pos['symbol'],
            'asset_type': pos.get('asset_type', 'forex'),
            'side': pos['side'],
            'entry_time': pos['entry_time'],
            'exit_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'entry_price': pos['entry_price'],
            'exit_price': round(exit_price, decimals),
            'units': pos['units'],
            'lots': pos.get('lots', 0),
            'lots_display': pos.get('lots_display', ''),
            'margin': pos['margin'],
            'pnl_jpy': pnl,
            'reason': reason
        }

        self.positions = [p for p in self.positions if p['id'] != pos_id]
        self.history.insert(0, record)
        self.save()
        return {'status': 'success', 'record': record}

    def update_positions_with_market_prices(self, current_prices: dict):
        """
        Check Stop Loss & Take Profit against current market prices and update unrealized PnL.
        current_prices format: {'USD/JPY': 153.25, ...}
        """
        auto_closed = []
        for pos in list(self.positions):
            symbol = pos['symbol']
            price = current_prices.get(symbol)
            if price is None:
                continue

            side = pos['side']
            sl = pos['stop_loss']
            tp = pos['take_profit']

            trigger_close = False
            close_reason = ""

            if side == 'BUY':
                if price <= sl:
                    trigger_close = True
                    close_reason = 'STOP_LOSS (損切り)'
                elif price >= tp:
                    trigger_close = True
                    close_reason = 'TAKE_PROFIT (利確)'
            elif side == 'SELL':
                if price >= sl:
                    trigger_close = True
                    close_reason = 'STOP_LOSS (損切り)'
                elif price <= tp:
                    trigger_close = True
                    close_reason = 'TAKE_PROFIT (利確)'

            if trigger_close:
                res = self.close_position(pos['id'], price, reason=close_reason)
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
            if quote_curr == 'JPY':
                pip_conv = 1.0
            elif quote_curr == 'CAD':
                pip_conv = 110.0
            elif quote_curr in ['USD', 'USDT']:
                pip_conv = 150.0
            else:
                pip_conv = 150.0

            entry_p = pos['entry_price']
            units = pos['units']
            side = pos['side']

            diff = (price - entry_p) if side == 'BUY' else (entry_p - price)
            pos_pnl = round(diff * units * pip_conv, 1)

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
            'history': self.history,
            'stats': {
                'total_trades': total_closed,
                'win_rate': win_rate,
                'profit_factor': profit_factor,
                'total_profit_jpy': round(total_profit, 1),
                'total_loss_jpy': round(total_loss, 1),
                'net_profit_jpy': round(self.balance - INITIAL_BALANCE, 1)
            }
        }
