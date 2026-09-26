"""
FX Trading Engine
- Technical Analysis (MACD, RSI, EMA, ATR, Bollinger Bands)
- Low-Risk Signal Generation
- Lot Size & Risk Management (for 100,000 JPY initial capital)
- Historical Backtesting Engine
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import ta

# Supported Currency Pairs with Optimized Risk Profiles (Plan D)
SUPPORTED_PAIRS = {
    'EUR/USD': {'ticker': 'EURUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'EUR', 'name': 'ユーロ/米ドル', 'sl_multiplier': 1.5, 'min_pips': 15},
    'GBP/USD': {'ticker': 'GBPUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'GBP', 'name': 'ポンド/米ドル', 'sl_multiplier': 1.6, 'min_pips': 18},
    'USD/CAD': {'ticker': 'USDCAD=X', 'pip_value': 0.0001, 'quote_currency': 'CAD', 'base_currency': 'USD', 'name': '米ドル/カナダドル', 'sl_multiplier': 1.5, 'min_pips': 15},
    'NZD/USD': {'ticker': 'NZDUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'NZD', 'name': 'NZドル/米ドル', 'sl_multiplier': 1.5, 'min_pips': 15},
    'AUD/JPY': {'ticker': 'AUDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'AUD', 'name': '豪ドル/円', 'sl_multiplier': 2.0, 'min_pips': 25}
}

# Cache to prevent rate limiting
_DATA_CACHE = {}
_CACHE_TIMEOUT = 60  # seconds

def fetch_pair_data(pair_symbol: str, timeframe: str = '1h', limit: int = 250) -> pd.DataFrame:
    """
    Fetch OHLCV data from Yahoo Finance.
    Timeframes: '15m', '1h', '4h', '1d'
    """
    pair_info = SUPPORTED_PAIRS.get(pair_symbol)
    if not pair_info:
        raise ValueError(f"Unsupported pair: {pair_symbol}")

    ticker = pair_info['ticker']
    now = datetime.now().timestamp()
    cache_key = f"{ticker}_{timeframe}_{limit}"

    if cache_key in _DATA_CACHE:
        cached_time, cached_df = _DATA_CACHE[cache_key]
        if now - cached_time < _CACHE_TIMEOUT:
            return cached_df.copy()

    # Map timeframe to yfinance period & interval
    if timeframe == '15m':
        period = '15d'
        interval = '15m'
    elif timeframe == '1h':
        period = '60d'
        interval = '1h'
    elif timeframe == '4h':
        # yfinance doesn't have 4h interval natively, so we fetch 1h and resample
        period = '180d'
        interval = '1h'
    elif timeframe == '1d':
        period = '1y'
        interval = '1d'
    else:
        period = '60d'
        interval = '1h'

    df = yf.download(ticker, period=period, interval=interval, progress=False, auto_adjust=True)

    if df.empty:
        raise RuntimeError(f"Failed to fetch market data for {pair_symbol}")

    # Flatten multi-level columns if present
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    # Clean data
    df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna()

    if timeframe == '4h':
        # Resample 1h to 4h
        df = df.resample('4h').agg({
            'Open': 'first',
            'High': 'max',
            'Low': 'min',
            'Close': 'last',
            'Volume': 'sum'
        }).dropna()

    # Do not slice to smaller than 100 rows so indicators (EMA200, MACD, ATR) can be computed cleanly
    if limit is not None and limit > 100 and len(df) > limit:
        df = df.iloc[-limit:]

    _DATA_CACHE[cache_key] = (now, df)
    return df.copy()

def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate Technical Indicators:
    - EMA 20, 50, 200
    - MACD (12, 26, 9)
    - RSI (14)
    - ATR (14)
    - Bollinger Bands (20, 2)
    """
    df = df.copy()

    # EMAs
    df['ema_20'] = ta.trend.EMAIndicator(df['Close'], window=20).ema_indicator()
    df['ema_50'] = ta.trend.EMAIndicator(df['Close'], window=50).ema_indicator()
    df['ema_200'] = ta.trend.EMAIndicator(df['Close'], window=min(len(df), 200)).ema_indicator()

    # MACD
    macd = ta.trend.MACD(df['Close'], window_slow=26, window_fast=12, window_sign=9)
    df['macd_line'] = macd.macd()
    df['macd_signal'] = macd.macd_signal()
    df['macd_hist'] = macd.macd_diff()

    # RSI
    df['rsi'] = ta.momentum.RSIIndicator(df['Close'], window=14).rsi()

    # ATR
    df['atr'] = ta.volatility.AverageTrueRange(df['High'], df['Low'], df['Close'], window=14).average_true_range()

    # Bollinger Bands
    bb = ta.volatility.BollingerBands(df['Close'], window=20, window_dev=2)
    df['bb_upper'] = bb.bollinger_hband()
    df['bb_mid'] = bb.bollinger_mavg()
    df['bb_lower'] = bb.bollinger_lband()

    # ADX (Average Directional Index - Trend Strength & Range Filter)
    adx_ind = ta.trend.ADXIndicator(df['High'], df['Low'], df['Close'], window=14)
    df['adx'] = adx_ind.adx()

    # EMA 50 Slope (momentum/direction of medium-term trend)
    df['ema_50_slope'] = df['ema_50'] - df['ema_50'].shift(3)

    return df

def analyze_low_risk_signal(df: pd.DataFrame, pair_symbol: str, account_balance: float = 100000.0, risk_pct: float = 1.5) -> dict:
    """
    Evaluate Low-Risk Trading Condition:
    1. Trend Filter: Price vs EMA 50 & EMA 200
    2. MACD Momentum: Golden Cross / Dead Cross + Histogram trend
    3. RSI Guard: Avoid overbought (>65) for BUY, oversold (<35) for SELL; Sweet spot for pullback (42-58)
    4. Volatility Check: ATR-based Stop Loss & Take Profit
    5. Lot Size Calculation: Sized so max loss = risk_pct% of account balance (e.g., 1.5% of 100,000 = 1,500 JPY)
    """
    if len(df) < 50:
        return {'status': 'INSUFFICIENT_DATA'}

    # Use CLOSED BAR (df.iloc[-2]) for signal determination to eliminate intra-bar repainting/flickering!
    # df.iloc[-1] is currently forming; using it causes signals to flip back-and-forth every minute as price ticks.
    # By using the closed bar, signals remain 100% stable throughout the entire 1-hour interval until the next bar completes.
    live_row = df.iloc[-1]
    closed_row = df.iloc[-2]       # Latest closed bar (1時間確定足)
    prev_closed = df.iloc[-3]      # 1 bar prior closed
    prev2_closed = df.iloc[-4]     # 2 bars prior closed

    # Closed bar timestamp string (e.g. "2026-09-25 21:00")
    closed_bar_time = closed_row.name.strftime('%Y-%m-%d %H:%M') if hasattr(closed_row.name, 'strftime') else str(closed_row.name)

    # Current market price for live execution & order pricing
    price = float(live_row['Close'])

    # Closed-bar indicator values for stable signal logic
    c_close = float(closed_row['Close'])
    ema_20 = float(closed_row['ema_20']) if not pd.isna(closed_row['ema_20']) else c_close
    ema_50 = float(closed_row['ema_50']) if not pd.isna(closed_row['ema_50']) else c_close
    ema_200 = float(closed_row['ema_200']) if not pd.isna(closed_row['ema_200']) else c_close

    macd = float(closed_row['macd_line'])
    macd_sig = float(closed_row['macd_signal'])
    macd_hist = float(closed_row['macd_hist'])
    prev_macd = float(prev_closed['macd_line'])
    prev_macd_sig = float(prev_closed['macd_signal'])
    prev_macd_hist = float(prev_closed['macd_hist'])
    prev2_macd_hist = float(prev2_closed['macd_hist'])

    rsi = float(closed_row['rsi'])
    atr = float(closed_row['atr']) if not pd.isna(closed_row['atr']) else (price * 0.005)
    adx = float(closed_row['adx']) if not pd.isna(closed_row['adx']) else 25.0
    ema_slope = float(closed_row['ema_50_slope']) if not pd.isna(closed_row['ema_50_slope']) else 0.0

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']

    # --- 1. ADX Trend Filter (Avoid choppy/ranging markets) ---
    has_trend_strength = (adx >= 20.0)

    # --- 2. MACD Cross & Momentum Check (MANDATORY FILTER) ---
    # Golden cross on recent closed bars (fresh cross or within last 2 bars)
    macd_just_golden_crossed = (prev_macd <= prev_macd_sig) and (macd > macd_sig)
    prev_golden_crossed = (float(prev2_closed['macd_line']) <= float(prev2_closed['macd_signal'])) and (prev_macd > prev_macd_sig) and (macd > macd_sig)
    macd_bullish_cross = macd_just_golden_crossed or prev_golden_crossed
    macd_bullish_momentum = (macd > macd_sig) and (macd_hist > prev_macd_hist) and (macd_hist > 0)

    # Dead cross on recent closed bars
    macd_just_dead_crossed = (prev_macd >= prev_macd_sig) and (macd < macd_sig)
    prev_dead_crossed = (float(prev2_closed['macd_line']) >= float(prev2_closed['macd_signal'])) and (prev_macd < prev_macd_sig) and (macd < macd_sig)
    macd_bearish_cross = macd_just_dead_crossed or prev_dead_crossed
    macd_bearish_momentum = (macd < macd_sig) and (macd_hist < prev_macd_hist) and (macd_hist < 0)

    # --- 3. Trend Alignment (EMA 200 & EMA 50 Slope) ---
    is_strong_uptrend = (c_close > ema_50) and (ema_50 > ema_200) and (c_close > ema_200) and (ema_slope > 0)
    is_uptrend = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (ema_slope >= -0.01)

    is_strong_downtrend = (c_close < ema_50) and (ema_50 < ema_200) and (c_close < ema_200) and (ema_slope < 0)
    is_downtrend = (c_close < ema_200 or (c_close < ema_50 and ema_50 <= ema_200)) and (ema_slope <= 0.01)

    # --- 4. RSI Guard (Overbought/Oversold & Pullback sweet spot) ---
    rsi_safe_buy = (40.0 <= rsi <= 62.0)
    rsi_safe_sell = (38.0 <= rsi <= 60.0)

    reasons = []
    action = 'NEUTRAL'
    action_jp = '様子見（Wait）'
    confidence = 30

    # =========================================================================
    # Strict Evaluation Logic: ADX (Trend Strength) + MACD + Trend + RSI
    # =========================================================================
    if has_trend_strength and is_uptrend and (macd_bullish_cross or macd_bullish_momentum) and rsi_safe_buy:
        # BUY CRITERIA MET
        if macd_bullish_cross and is_strong_uptrend and (42 <= rsi <= 58):
            action = 'STRONG_BUY'
            action_jp = '低リスク【買い】'
            confidence = 88
            reasons.append("【確定足】MACDゴールデンクロス発生（シグナル明確上抜け）")
            reasons.append(f"ADX({adx:.1f})が上昇トレンドの強い勢いを確認")
            reasons.append("EMA200・EMA50ともに上回る強力な上昇トレンド中")
            reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の押し目反発エリア")
        else:
            action = 'BUY'
            action_jp = '押し目【買い検討】'
            confidence = 72
            if macd_bullish_cross:
                reasons.append("【確定足】MACDゴールデンクロス確認済み")
            else:
                reasons.append("【確定足】MACD買いモメンタム加速中（ヒストグラム拡大）")
            reasons.append(f"ADX({adx:.1f})がレンジを脱しトレンド発生を確認")
            reasons.append("価格が長期EMA200の上を推移（上昇基調）")
            reasons.append(f"RSI({rsi:.1f})が過熱感なく健全な水準")

    elif has_trend_strength and is_downtrend and (macd_bearish_cross or macd_bearish_momentum) and rsi_safe_sell:
        # SELL CRITERIA MET
        if macd_bearish_cross and is_strong_downtrend and (42 <= rsi <= 58):
            action = 'STRONG_SELL'
            action_jp = '低リスク【売り】'
            confidence = 88
            reasons.append("【確定足】MACDデッドクロス発生（シグナル明確下抜け）")
            reasons.append(f"ADX({adx:.1f})が下降トレンドの強い勢いを確認")
            reasons.append("EMA200・EMA50ともに下回る強力な下降トレンド中")
            reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の戻り売りエリア")
        else:
            action = 'SELL'
            action_jp = '戻り目【売り検討】'
            confidence = 72
            if macd_bearish_cross:
                reasons.append("【確定足】MACDデッドクロス確認済み")
            else:
                reasons.append("【確定足】MACD売りモメンタム加速中（ヒストグラム陰転拡大）")
            reasons.append(f"ADX({adx:.1f})がレンジを脱しトレンド発生を確認")
            reasons.append("価格が長期EMA200の下を推移（下降基調）")
            reasons.append(f"RSI({rsi:.1f})が安値警戒なく健全な水準")

    else:
        # NEUTRAL (WAIT) - Explain exactly why
        action = 'NEUTRAL'
        action_jp = '様子見（Wait）'
        confidence = 35

        if not has_trend_strength:
            reasons.append(f"ADX({adx:.1f} < 20)低調：方向感のないもみ合いレンジ相場（エントリー見送り）")
        elif not (macd_bullish_cross or macd_bullish_momentum or macd_bearish_cross or macd_bearish_momentum):
            reasons.append("MACDに明確なクロス・モメンタムが発生していません（待機推奨）")
        elif is_uptrend and not rsi_safe_buy:
            if rsi > 62:
                reasons.append(f"RSI({rsi:.1f})が高値警戒水準（高値掴みを避けるため見送り）")
            else:
                reasons.append(f"RSI({rsi:.1f})の押し目形成待ち")
        elif is_downtrend and not rsi_safe_sell:
            if rsi < 38:
                reasons.append(f"RSI({rsi:.1f})が安値警戒水準（底値売りを避けるため見送り）")
            else:
                reasons.append(f"RSI({rsi:.1f})の戻り目形成待ち")
        elif not is_uptrend and not is_downtrend:
            reasons.append("EMA50の傾きが水平または逆行しておりトレンド不十分")
        else:
            reasons.append("低リスク条件が全て揃っていないため待機を推奨")

    reasons.append("※1時間足（確定足）基準で判定中（次の足確定までシグナル固定・ブレ防止）")

    # --- Risk Management: Currency-Specific Optimized SL, TP, and Lot Calculation ---
    sl_mult = pair_info.get('sl_multiplier', 1.5)
    min_pips = pair_info.get('min_pips', 15)
    sl_distance = max(atr * sl_mult, min_pips * pip_val)
    tp_distance = sl_distance * 1.8  # Risk:Reward = 1 : 1.8

    quote_curr = pair_info['quote_currency']
    is_jpy_quote = (quote_curr == 'JPY')
    pip_conv = 1.0 if is_jpy_quote else (110.0 if quote_curr == 'CAD' else 150.0)
    decimals = 3 if is_jpy_quote else 5

    if action in ['STRONG_BUY', 'BUY']:
        sl_price = round(price - sl_distance, decimals)
        tp_price = round(price + tp_distance, decimals)
    elif action in ['STRONG_SELL', 'SELL']:
        sl_price = round(price + sl_distance, decimals)
        tp_price = round(price - tp_distance, decimals)
    else:
        sl_price = round(price - sl_distance, decimals)
        tp_price = round(price + tp_distance, decimals)

    # Risk in JPY: risk_pct% of account balance (e.g. 1.5% of 100,000 = 1,500 JPY)
    max_loss_jpy = round(account_balance * (risk_pct / 100.0), 0)
    
    # Calculate recommended units (currency quantity)
    # SL distance in pips
    sl_pips = sl_distance / pip_val

    # Loss per unit in JPY
    loss_per_unit = sl_distance * pip_conv
    if loss_per_unit > 0:
        recommended_units = int(max_loss_jpy / loss_per_unit)
    else:
        recommended_units = 1000

    # Minimum 1,000 units (国内FXのミニロット 0.01 Lot = 1,000通貨単位)
    recommended_units = max(1000, (recommended_units // 1000) * 1000)

    # Standard Domestic Leverage = 25x
    # Required margin in JPY
    required_margin = round((recommended_units * price * pip_conv) / 25.0, 0)

    # Cap units if required margin exceeds 70% of balance (Leverage safety)
    max_margin_allowed = account_balance * 0.70
    if required_margin > max_margin_allowed:
        scaling = max_margin_allowed / required_margin
        recommended_units = max(1000, int((recommended_units * scaling) // 1000) * 1000)
        required_margin = round((recommended_units * price * pip_conv) / 25.0, 0)

    # Lots (1 Lot = 100,000 units, 0.1 Lot = 10,000 units, 0.01 Lot = 1,000 units)
    recommended_lots = round(recommended_units / 100000.0, 3)

    expected_profit_jpy = round(max_loss_jpy * 1.8, 0)

    # Determine readable MACD status label
    if macd_bullish_cross:
        macd_status = "GC発生(上抜け)"
    elif macd_bullish_momentum:
        macd_status = "買いモメンタム拡大"
    elif macd_bearish_cross:
        macd_status = "DC発生(下抜け)"
    elif macd_bearish_momentum:
        macd_status = "売りモメンタム拡大"
    else:
        macd_status = "中立(クロス待ち)"

    return {
        'symbol': pair_symbol,
        'name': pair_info['name'],
        'current_price': price,
        'bar_time': closed_bar_time,
        'action': action,
        'action_jp': action_jp,
        'confidence': confidence,
        'reasons': reasons,
        'indicators': {
            'rsi': round(rsi, 2),
            'adx': round(adx, 1),
            'macd_line': round(macd, 4),
            'macd_signal': round(macd_sig, 4),
            'macd_hist': round(macd_hist, 4),
            'macd_status': macd_status,
            'ema_20': round(ema_20, decimals),
            'ema_50': round(ema_50, decimals),
            'ema_200': round(ema_200, decimals),
            'atr': round(atr, 4)
        },
        'trade_plan': {
            'entry_price': price,
            'stop_loss': sl_price,
            'take_profit': tp_price,
            'sl_pips': round(sl_pips, 1),
            'tp_pips': round(sl_pips * 1.8, 1),
            'risk_reward_ratio': '1 : 1.8',
            'recommended_units': recommended_units,
            'recommended_lots': recommended_lots,
            'estimated_loss_jpy': max_loss_jpy,
            'estimated_profit_jpy': expected_profit_jpy,
            'required_margin_jpy': required_margin,
            'margin_usage_pct': round((required_margin / account_balance) * 100, 1),
            'effective_leverage': round((required_margin * 25.0) / account_balance, 1)
        }
    }

def run_backtest(pair_symbol: str, timeframe: str = '1h', initial_balance: float = 100000.0, risk_pct: float = 1.5, lookback: int = 400) -> dict:
    """
    Run backtest on historical data with the low-risk MACD/RSI strategy.
    """
    df = fetch_pair_data(pair_symbol, timeframe=timeframe, limit=lookback)
    df = compute_indicators(df)

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']
    quote_curr = pair_info['quote_currency']
    is_jpy_quote = (quote_curr == 'JPY')
    pip_conv = 1.0 if is_jpy_quote else (110.0 if quote_curr == 'CAD' else 150.0)
    decimals = 3 if is_jpy_quote else 5

    balance = initial_balance
    equity_curve = []
    trades = []
    active_position = None

    # Skip first 60 rows for indicator warmup
    for i in range(60, len(df)):
        sub_df = df.iloc[:i+1]
        current_bar = sub_df.iloc[-1]
        prev_bar = sub_df.iloc[-2]
        price = float(current_bar['Close'])
        high = float(current_bar['High'])
        low = float(current_bar['Low'])
        bar_time = current_bar.name.strftime('%Y-%m-%d %H:%M')

        # Check open position exit
        if active_position is not None:
            pos_type = active_position['type']
            sl = active_position['sl']
            tp = active_position['tp']
            units = active_position['units']
            entry_p = active_position['entry_price']

            closed = False
            exit_price = None
            exit_reason = None

            if pos_type == 'BUY':
                if low <= sl:
                    closed = True
                    exit_price = sl
                    exit_reason = 'STOP_LOSS (損切り)'
                elif high >= tp:
                    closed = True
                    exit_price = tp
                    exit_reason = 'TAKE_PROFIT (利確)'
            elif pos_type == 'SELL':
                if high >= sl:
                    closed = True
                    exit_price = sl
                    exit_reason = 'STOP_LOSS (損切り)'
                elif low <= tp:
                    closed = True
                    exit_price = tp
                    exit_reason = 'TAKE_PROFIT (利確)'

            if closed:
                # Calculate PnL in JPY
                diff = (exit_price - entry_p) if pos_type == 'BUY' else (entry_p - exit_price)
                pnl_jpy = diff * units * pip_conv

                balance += pnl_jpy
                active_position['exit_time'] = bar_time
                active_position['exit_price'] = exit_price
                active_position['pnl_jpy'] = round(pnl_jpy, 1)
                active_position['exit_reason'] = exit_reason
                active_position['return_pct'] = round((pnl_jpy / active_position['margin']) * 100, 2)
                trades.append(active_position)
                active_position = None

        # Record equity
        equity_curve.append({
            'time': bar_time,
            'balance': round(balance, 1)
        })

        # Signal check only if no active position
        if active_position is None:
            c_price = float(current_bar['Close'])
            ema_20 = float(current_bar['ema_20'])
            ema_50 = float(current_bar['ema_50'])
            ema_200 = float(current_bar['ema_200'])
            ema_slope = float(current_bar['ema_50_slope']) if not pd.isna(current_bar['ema_50_slope']) else 0.0

            macd = float(current_bar['macd_line'])
            macd_sig = float(current_bar['macd_signal'])
            macd_hist = float(current_bar['macd_hist'])
            prev_macd = float(prev_bar['macd_line'])
            prev_sig = float(prev_bar['macd_signal'])
            prev_hist = float(prev_bar['macd_hist'])

            rsi = float(current_bar['rsi'])
            atr = float(current_bar['atr']) if not pd.isna(current_bar['atr']) else (price * 0.005)
            adx = float(current_bar['adx']) if not pd.isna(current_bar['adx']) else 25.0

            sl_mult = pair_info.get('sl_multiplier', 1.5)
            min_pips = pair_info.get('min_pips', 15)

            # 1. ADX Trend Filter (Avoid choppy range markets)
            has_trend_strength = (adx >= 20.0)

            # 2. MACD Golden/Dead Cross or Momentum
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_bullish_mom = (macd > macd_sig) and (macd_hist > prev_hist) and (macd_hist > 0)

            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)
            macd_bearish_mom = (macd < macd_sig) and (macd_hist < prev_hist) and (macd_hist < 0)

            # 3. Trend Alignment
            is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01)
            is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01)

            # Buy Signal: ADX >= 20 + Bull Trend + MACD + RSI 40-62
            if has_trend_strength and is_bull_trend and (macd_cross_up or macd_bullish_mom) and (40 <= rsi <= 62):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price - sl_dist
                tp = price + tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                margin = (units * price * pip_conv) / 25.0

                active_position = {
                    'symbol': pair_symbol,
                    'type': 'BUY',
                    'entry_time': bar_time,
                    'entry_price': price,
                    'sl': round(sl, decimals),
                    'tp': round(tp, decimals),
                    'units': units,
                    'margin': round(margin, 1)
                }

            # Sell Signal: ADX >= 20 + Bear Trend + MACD + RSI 38-60
            elif has_trend_strength and is_bear_trend and (macd_cross_down or macd_bearish_mom) and (38 <= rsi <= 60):
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * 1.8
                sl = price + sl_dist
                tp = price - tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv
                units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                margin = (units * price * pip_conv) / 25.0

                active_position = {
                    'symbol': pair_symbol,
                    'type': 'SELL',
                    'entry_time': bar_time,
                    'entry_price': price,
                    'sl': round(sl, decimals),
                    'tp': round(tp, decimals),
                    'units': units,
                    'margin': round(margin, 1)
                }

    # Summary Stats
    total_trades = len(trades)
    winning_trades = [t for t in trades if t['pnl_jpy'] > 0]
    losing_trades = [t for t in trades if t['pnl_jpy'] < 0]

    win_count = len(winning_trades)
    loss_count = len(losing_trades)
    win_rate = round((win_count / total_trades * 100), 1) if total_trades > 0 else 0.0

    total_profit = sum(t['pnl_jpy'] for t in winning_trades)
    total_loss = abs(sum(t['pnl_jpy'] for t in losing_trades))
    profit_factor = round(total_profit / total_loss, 2) if total_loss > 0 else (999.0 if total_profit > 0 else 0.0)

    net_pnl = balance - initial_balance
    roi_pct = round((net_pnl / initial_balance) * 100, 2)

    # Max Drawdown
    peak = initial_balance
    max_dd = 0.0
    for eq in equity_curve:
        b = eq['balance']
        if b > peak:
            peak = b
        dd = (peak - b) / peak * 100
        if dd > max_dd:
            max_dd = dd

    return {
        'initial_balance': initial_balance,
        'final_balance': round(balance, 1),
        'net_pnl': round(net_pnl, 1),
        'roi_pct': roi_pct,
        'total_trades': total_trades,
        'win_count': win_count,
        'loss_count': loss_count,
        'win_rate': win_rate,
        'profit_factor': profit_factor,
        'max_drawdown_pct': round(max_dd, 1),
        'trades': trades[-15:], # Last 15 trades for display
        'equity_curve': equity_curve[::max(1, len(equity_curve)//50)] # sample 50 points
    }
