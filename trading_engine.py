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
import pytz
import ta

# Supported Currency Pairs & Crypto with Optimized Risk Profiles (Top 3 Forex + 4 Crypto + 5 CFD)
SUPPORTED_PAIRS = {
    # === FX (外国為替) バックテスト成績上位3銘柄 ===
    'GBP/USD': {'ticker': 'GBPUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'GBP', 'name': 'ポンド/米ドル', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 22.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'AUD/JPY': {'ticker': 'AUDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'AUD', 'name': '豪ドル/円', 'sl_multiplier': 2.0, 'min_pips': 25, 'adx_threshold': 20.0, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'EUR/USD': {'ticker': 'EURUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'EUR', 'name': 'ユーロ/米ドル', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 22.0, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},

    # === Crypto (暗号資産) ===
    'BTC/USDT': {'ticker': 'BTC-USD', 'pip_value': 1.0, 'quote_currency': 'USDT', 'base_currency': 'BTC', 'name': 'ビットコイン/USDT', 'sl_multiplier': 2.0, 'min_pips': 100, 'adx_threshold': 20.0, 'asset_type': 'crypto', 'decimals': 2, 'leverage': 2.0, 'min_units': 0.0001, 'unit_step': 0.0001, 'unit_name': 'BTC', 'icon': 'fa-brands fa-bitcoin', 'badge_color': '#f59e0b'},
    'ETH/USDT': {'ticker': 'ETH-USD', 'pip_value': 0.1, 'quote_currency': 'USDT', 'base_currency': 'ETH', 'name': 'イーサリアム/USDT', 'sl_multiplier': 2.0, 'min_pips': 5.0, 'adx_threshold': 23.0, 'asset_type': 'crypto', 'decimals': 2, 'leverage': 2.0, 'min_units': 0.001, 'unit_step': 0.001, 'unit_name': 'ETH', 'icon': 'fa-brands fa-ethereum', 'badge_color': '#6366f1'},
    'XRP/USDT': {'ticker': 'XRP-USD', 'pip_value': 0.0001, 'quote_currency': 'USDT', 'base_currency': 'XRP', 'name': 'リップル/USDT', 'sl_multiplier': 2.5, 'min_pips': 0.01, 'adx_threshold': 20.0, 'asset_type': 'crypto', 'decimals': 4, 'leverage': 2.0, 'min_units': 1.0, 'unit_step': 1.0, 'unit_name': 'XRP', 'icon': 'fa-solid fa-xmark', 'badge_color': '#0ea5e9'},
    'BNB/USDT': {'ticker': 'BNB-USD', 'pip_value': 0.1, 'quote_currency': 'USDT', 'base_currency': 'BNB', 'name': 'バイナンスコイン/USDT', 'sl_multiplier': 2.0, 'min_pips': 1.0, 'adx_threshold': 25.0, 'asset_type': 'crypto', 'decimals': 2, 'leverage': 2.0, 'min_units': 0.01, 'unit_step': 0.01, 'unit_name': 'BNB', 'icon': 'fa-solid fa-coins', 'badge_color': '#eab308'},

    # === CFD (株価指数 & 商品) 高勝率厳選5銘柄（全期間黒字・JP225除外/COPPER採用） ===
    'SILVER': {'ticker': 'SI=F', 'pip_value': 0.01, 'quote_currency': 'USD', 'base_currency': 'XAG', 'name': '銀 (Silver/XAG)', 'sl_multiplier': 2.0, 'min_pips': 20, 'adx_threshold': 18.0, 'risk_reward': 1.8, 'asset_type': 'cfd', 'decimals': 3, 'leverage': 20.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': 'oz', 'icon': 'fa-solid fa-gem', 'badge_color': '#94a3b8'},
    'COPPER': {'ticker': 'HG=F', 'pip_value': 0.0005, 'quote_currency': 'USD', 'base_currency': 'COPPER', 'name': '銅 (Copper先物)', 'sl_multiplier': 1.5, 'min_pips': 10, 'adx_threshold': 20.0, 'risk_reward': 1.8, 'asset_type': 'cfd', 'decimals': 4, 'leverage': 20.0, 'min_units': 10.0, 'unit_step': 10.0, 'unit_name': 'ポンド(lbs)', 'icon': 'fa-solid fa-cube', 'badge_color': '#b45309'},
    'US500': {'ticker': 'ES=F', 'pip_value': 0.25, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'S&P 500', 'sl_multiplier': 2.2, 'min_pips': 15, 'adx_threshold': 24.0, 'risk_reward': 1.8, 'asset_type': 'cfd', 'decimals': 2, 'leverage': 10.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': '枚', 'icon': 'fa-solid fa-arrow-trend-up', 'badge_color': '#3b82f6'},
    'GOLD': {'ticker': 'GC=F', 'pip_value': 0.1, 'quote_currency': 'USD', 'base_currency': 'XAU', 'name': '金 (Gold/XAU)', 'sl_multiplier': 2.2, 'min_pips': 20, 'adx_threshold': 18.0, 'risk_reward': 1.8, 'asset_type': 'cfd', 'decimals': 2, 'leverage': 20.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': 'oz', 'icon': 'fa-solid fa-coins', 'badge_color': '#eab308'},
    'US100': {'ticker': 'NQ=F', 'pip_value': 1.0, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'ナスダック100', 'sl_multiplier': 2.2, 'min_pips': 25, 'adx_threshold': 26.0, 'risk_reward': 1.8, 'asset_type': 'cfd', 'decimals': 1, 'leverage': 10.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': '枚', 'icon': 'fa-solid fa-chart-line', 'badge_color': '#6366f1'}
}

# Cache to prevent rate limiting
_DATA_CACHE = {}
_CACHE_TIMEOUT = 300  # seconds (5 minutes)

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

    # Map timeframe to yfinance period & interval based on requested limit
    if timeframe == '15m':
        period = '60d' if limit and limit > 600 else '15d'
        interval = '15m'
    elif timeframe == '1h':
        if limit and limit > 5000:
            period = '730d'   # ~24 months (2 years)
        elif limit and limit > 2500:
            period = '365d'   # ~12 months (1 year)
        elif limit and limit > 750:
            period = '180d'   # ~6 months
        else:
            period = '60d'    # ~2 months
        interval = '1h'
    elif timeframe == '4h':
        # yfinance doesn't have 4h interval natively, so we fetch 1h and resample
        if limit and limit > 2000:
            period = '730d'
        elif limit and limit > 1000:
            period = '365d'
        else:
            period = '180d'
        interval = '1h'
    elif timeframe == '1d':
        if limit and limit > 1500:
            period = '10y'
        elif limit and limit > 500:
            period = '5y'
        elif limit and limit > 250:
            period = '2y'
        else:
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

def check_economic_news_guard(dt, pair_symbol: str) -> tuple:
    """
    Check if the given datetime falls into a high-risk economic calendar window.
    High impact events:
    1. US Non-Farm Payrolls (NFP / 米雇用統計): 1st Friday of the month, 19:00 - 23:30 JST (announcement at 21:30 or 22:30)
    2. US CPI (米消費者物価指数): Mid-month (days 10-15), 20:30 - 23:00 JST
    3. RBA Interest Rate (豪中銀政策金利): 1st Tuesday of the month, 13:00 - 15:30 JST (AUD pairs only)
    4. Weekend close / open risk: Friday late night 23:30 - Saturday market close, Monday market open 05:00 - 07:30 JST
    """
    if dt is None:
        return False, ""

    try:
        if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
            jst_dt = dt.astimezone(pytz.timezone('Asia/Tokyo'))
        elif isinstance(dt, str):
            parsed = pd.to_datetime(dt)
            if parsed.tzinfo is not None:
                jst_dt = parsed.astimezone(pytz.timezone('Asia/Tokyo'))
            else:
                jst_dt = pytz.timezone('Asia/Tokyo').localize(parsed)
        else:
            jst_dt = pytz.timezone('Asia/Tokyo').localize(dt)
    except Exception:
        return False, ""

    weekday = jst_dt.weekday() # 0: Mon, 1: Tue, ..., 4: Fri, 5: Sat, 6: Sun
    day = jst_dt.day
    hour = jst_dt.hour
    minute = jst_dt.minute

    # 1. US NFP (米雇用統計) - First Friday of month (day <= 7, Friday, 19:00 to 23:30 JST)
    if weekday == 4 and day <= 7:
        if (19 <= hour <= 22) or (hour == 23 and minute <= 30):
            return True, "【超重要指標警戒】米雇用統計（毎月第1金曜21:30発表）の警戒時間帯です。急変動・スプレッド拡大・ダマシリスクを避けるため新規エントリーを完全抑止します"

    # 2. US CPI - Mid-month (days 10 to 15, weekday, 20:30 to 23:00 JST)
    if weekday in [1, 2, 3, 4] and 10 <= day <= 15:
        if (hour == 20 and minute >= 30) or (hour in [21, 22]):
            return True, "【超重要指標警戒】米CPI（消費者物価指数）発表前後のため、突発的な急変動リスクを避けて見送ります"

    # 3. RBA Decision (豪中銀政策金利) - 1st Tuesday of month, 13:00 - 15:30 JST (for AUD pairs)
    if 'AUD' in pair_symbol and weekday == 1 and day <= 7:
        if 13 <= hour <= 15:
            return True, "【豪中銀(RBA)金利発表警戒】豪中銀の政策金利発表前後のため、豪ドル関連の急変動を避けて見送ります"

    # 4. Weekend close / Monday open risk
    if weekday == 4 and (hour >= 23 and minute >= 30):
        return True, "【週末クローズ警戒】金曜深夜〜週末クローズ直前のため、週明けの窓開け（ギャップ）や流動性低下リスクを避けて見送ります"
    if weekday == 0 and hour < 7:
        return True, "【週初オープン警戒】月曜早朝の低流動性・スプレッド拡大リスクを避けて見送ります"

    return False, ""

def check_support_resistance_guard(df: pd.DataFrame, price: float, c_close: float, atr: float, pip_val: float) -> tuple:
    """
    Check if price is too close to recent session support/resistance.
    Prevents buying right into resistance or selling right into support.
    Returns:
        (pass_buy, pass_sell, warning_reason)
    """
    if len(df) < 18:
        return True, True, ""

    # Look back past 12-16 bars (approx 12-16 hours session range)
    lookback = min(14, len(df) - 3)
    recent_low = float(df['Low'].iloc[-lookback-2:-2].min())
    recent_high = float(df['High'].iloc[-lookback-2:-2].max())

    # Safety buffer: 0.75 * ATR or 15 pips
    buffer = max(atr * 0.75, 15 * pip_val)
    breakout_margin = atr * 0.25

    pass_buy = True
    pass_sell = True
    warning = ""

    # Check SELL near Support:
    # If closed bar or current price is sitting right above recent_low (within buffer),
    # but hasn't decisively broken down below it, selling here is extremely prone to bounce / bear trap.
    near_support = (c_close <= recent_low + buffer or price <= recent_low + buffer) and \
                   (c_close >= recent_low - breakout_margin and price >= recent_low - breakout_margin)
    if near_support:
        pass_sell = False
        dist_pips = (min(c_close, price) - recent_low) / pip_val
        warning = f"【サポート接近警戒】直近安値支持線（{recent_low:.3f}付近、距離{dist_pips:.1f}pips）に近接。底値反発（バウンス）リスクが高いため売り見送り（安値売り掴み防止）"

    # Check BUY near Resistance:
    # If closed bar or current price is sitting right below recent_high (within buffer),
    # but hasn't decisively broken out above it, buying here is prone to pullback / bull trap.
    near_resistance = (c_close >= recent_high - buffer or price >= recent_high - buffer) and \
                      (c_close <= recent_high + breakout_margin and price <= recent_high + breakout_margin)
    if near_resistance:
        pass_buy = False
        dist_pips = (recent_high - max(c_close, price)) / pip_val
        warning = f"【レジスタンス接近警戒】直近高値抵抗線（{recent_high:.3f}付近、距離{dist_pips:.1f}pips）に近接。天井反落リスクが高いため買い見送り（高値買い掴み防止）"

    return pass_buy, pass_sell, warning

def analyze_low_risk_signal(df: pd.DataFrame, pair_symbol: str, account_balance: float = 100000.0, risk_pct: float = 1.5, df_4h: pd.DataFrame = None) -> dict:
    """
    Evaluate Low-Risk Trading Condition:
    1. Trend Filter: Price vs EMA 50 & EMA 200
    2. MACD Momentum: Golden Cross / Dead Cross + Histogram trend
    3. RSI Guard: Avoid overbought (>65) for BUY, oversold (<35) for SELL; Sweet spot for pullback (42-58)
    4. 4H RSI Anti-Reversal Guard: Avoid buying when 4H RSI >= 70 (overbought) or selling when 4H RSI <= 30 (oversold)
    5. Volatility Check: ATR-based Stop Loss & Take Profit
    6. Lot Size Calculation: Sized so max loss = risk_pct% of account balance (e.g., 1.5% of 100,000 = 1,500 JPY)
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

    # Fetch and compute 4H RSI if not provided
    rsi_4h = None
    if df_4h is None:
        try:
            df_4h_fetched = fetch_pair_data(pair_symbol, timeframe='4h', limit=50)
            df_4h_fetched = compute_indicators(df_4h_fetched)
            if len(df_4h_fetched) >= 20 and 'rsi' in df_4h_fetched.columns:
                row_4h = df_4h_fetched.iloc[-2] if len(df_4h_fetched) >= 2 else df_4h_fetched.iloc[-1]
                val_4h = row_4h['rsi']
                if not pd.isna(val_4h):
                    rsi_4h = float(val_4h)
        except Exception:
            rsi_4h = None
    elif len(df_4h) >= 20 and 'rsi' in df_4h.columns:
        row_4h = df_4h.iloc[-2] if len(df_4h) >= 2 else df_4h.iloc[-1]
        val_4h = row_4h['rsi']
        if not pd.isna(val_4h):
            rsi_4h = float(val_4h)

    # 4H RSI Overbought / Oversold Guard (Anti-Reversal Filter)
    # - If 4H RSI <= 30.0: Extreme oversold, high bounce risk -> Block SELL
    # - If 4H RSI >= 70.0: Extreme overbought, high pullback risk -> Block BUY
    pass_4h_rsi_buy = (rsi_4h < 70.0) if rsi_4h is not None else True
    pass_4h_rsi_sell = (rsi_4h > 30.0) if rsi_4h is not None else True

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']
    adx_threshold = pair_info.get('adx_threshold', 20.0)

    # --- 1. ADX Trend Filter (Avoid choppy/ranging markets) ---
    has_trend_strength = (adx >= adx_threshold)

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

    # --- 3. Trend Alignment (EMA 200, EMA 50 Slope & EMA 20/50 Alignment) ---
    ema_aligned_bull = (ema_20 >= ema_50)
    ema_aligned_bear = (ema_20 <= ema_50)

    is_strong_uptrend = (c_close > ema_50) and (ema_50 > ema_200) and (c_close > ema_200) and (ema_slope > 0) and ema_aligned_bull
    is_uptrend = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (ema_slope >= -0.01) and ema_aligned_bull

    is_strong_downtrend = (c_close < ema_50) and (ema_50 < ema_200) and (c_close < ema_200) and (ema_slope < 0) and ema_aligned_bear
    is_downtrend = (c_close < ema_200 or (c_close < ema_50 and ema_50 <= ema_200)) and (ema_slope <= 0.01) and ema_aligned_bear

    # --- 4. RSI Guard (Overbought/Oversold & Pullback sweet spot) ---
    rsi_safe_buy = (40.0 <= rsi <= 62.0)
    rsi_safe_sell = (38.0 <= rsi <= 60.0)

    # --- 5. Economic Calendar / High-Impact News Filter ---
    is_news_risk, news_reason = check_economic_news_guard(closed_row.name, pair_symbol)

    # --- 6. Support / Resistance Proximity Guard (Anti-Trap) ---
    pass_sr_buy, pass_sr_sell, sr_warning = check_support_resistance_guard(df, price, c_close, atr, pip_val)

    # --- 7. MACD Momentum Threshold (Filter flat/weak crosses) ---
    min_macd_hist = max(atr * 0.015, 0.002)
    has_macd_momentum_buy = abs(macd_hist) >= min_macd_hist
    has_macd_momentum_sell = abs(macd_hist) >= min_macd_hist

    reasons = []
    action = 'NEUTRAL'
    action_jp = '様子見（Wait）'
    confidence = 30

    # =========================================================================
    # Strict Evaluation Logic: News Filter + S/R Guard + ADX + MACD Fresh Cross + Trend + RSI + 4H RSI
    # =========================================================================
    if is_news_risk:
        # High-impact news window (e.g. US NFP, CPI): Completely block new entry
        action = 'NEUTRAL'
        action_jp = '様子見（重要指標警戒）'
        confidence = 20
        reasons.append(news_reason)

    elif has_trend_strength and is_uptrend and macd_bullish_cross and rsi_safe_buy:
        # BUY CRITERIA MET (Fresh Cross Only)
        if not pass_4h_rsi_buy:
            action = 'NEUTRAL'
            action_jp = '様子見（Wait）'
            confidence = 45
            reasons.append(f"【上位足過熱警戒】4時間足RSI({rsi_4h:.1f} >= 70)が買われすぎ水準のため、天井掴み・反落リスクを警戒し買い見送り")
        elif not pass_sr_buy:
            action = 'NEUTRAL'
            action_jp = '様子見（レジスタンス警戒）'
            confidence = 45
            reasons.append(sr_warning)
        elif is_strong_uptrend and (42 <= rsi <= 58) and has_macd_momentum_buy:
            action = 'STRONG_BUY'
            action_jp = '低リスク【買い】'
            confidence = 88
            reasons.append("【確定足】MACDゴールデンクロス発生（シグナル明確上抜け・初動検知）")
            reasons.append(f"ADX({adx:.1f} >= {adx_threshold:.0f})が上昇トレンドの強い勢いを確認")
            reasons.append("EMA200・EMA50ともに上回り、短中期EMA(20>=50)も上昇順張り一致")
            reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の押し目反発エリア")
            if rsi_4h is not None:
                reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も過熱感なく上昇余地あり")
        else:
            action = 'BUY'
            action_jp = '押し目【買い検討】'
            confidence = 75
            reasons.append("【確定足】MACDゴールデンクロス確認済み（波の初動エントリー）")
            reasons.append(f"ADX({adx:.1f} >= {adx_threshold:.0f})がレンジを脱しトレンド発生を確認")
            reasons.append("EMA20がEMA50の上を推移（短中期の順張り方向が一致）")
            reasons.append(f"RSI({rsi:.1f})が過熱感なく健全な水準")
            if rsi_4h is not None:
                reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も過熱感なし")

    elif has_trend_strength and is_downtrend and macd_bearish_cross and rsi_safe_sell:
        # SELL CRITERIA MET (Fresh Cross Only)
        if not pass_4h_rsi_sell:
            action = 'NEUTRAL'
            action_jp = '様子見（Wait）'
            confidence = 45
            reasons.append(f"【上位足底値警戒】4時間足RSI({rsi_4h:.1f} <= 30)が極度の売られすぎ水準のため、底値反発・急上昇リスクを警戒し売り見送り")
        elif not pass_sr_sell:
            action = 'NEUTRAL'
            action_jp = '様子見（サポート警戒）'
            confidence = 45
            reasons.append(sr_warning)
        elif is_strong_downtrend and (42 <= rsi <= 58) and has_macd_momentum_sell:
            action = 'STRONG_SELL'
            action_jp = '低リスク【売り】'
            confidence = 88
            reasons.append("【確定足】MACDデッドクロス発生（シグナル明確下抜け・初動検知）")
            reasons.append(f"ADX({adx:.1f} >= {adx_threshold:.0f})が下降トレンドの強い勢いを確認")
            reasons.append("EMA200・EMA50ともに下回り、短中期EMA(20<=50)も下降順張り一致")
            reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の戻り売りエリア")
            if rsi_4h is not None:
                reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も安値警戒なく適正水準")
        else:
            action = 'SELL'
            action_jp = '戻り目【売り検討】'
            confidence = 75
            reasons.append("【確定足】MACDデッドクロス確認済み（波の初動エントリー）")
            reasons.append(f"ADX({adx:.1f} >= {adx_threshold:.0f})がレンジを脱しトレンド発生を確認")
            reasons.append("EMA20がEMA50の下を推移（短中期の順張り方向が一致）")
            reasons.append(f"RSI({rsi:.1f})が安値警戒なく健全な水準")
            if rsi_4h is not None:
                reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も安値警戒なし")

    else:
        # NEUTRAL (WAIT) - Explain exactly why
        action = 'NEUTRAL'
        action_jp = '様子見（Wait）'
        confidence = 35

        if not has_trend_strength:
            reasons.append(f"ADX({adx:.1f} < {adx_threshold:.0f})低調：方向感のないもみ合いレンジ相場（ダマシ回避のため見送り推奨）")
        elif not (macd_bullish_cross or macd_bearish_cross):
            reasons.append("MACDに明確なクロス初動（ゴールデン/デッドクロス）が発生していません（待機推奨）")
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
            if not ema_aligned_bull and not ema_aligned_bear:
                reasons.append("短中期EMA(20/50)の序列が不一致（ダマシ回避のため見送り推奨）")
            else:
                reasons.append("EMA50の傾きが水平または逆行しておりトレンド不十分")
        else:
            reasons.append("低リスク条件が全て揃っていないため待機を推奨")

    reasons.append("※1時間足（確定足）基準で判定中（次の足確定までシグナル固定・ブレ防止）")

    # --- Risk Management: Currency/Crypto Optimized SL, TP, and Lot Calculation ---
    sl_mult = pair_info.get('sl_multiplier', 1.5)
    min_pips = pair_info.get('min_pips', 15)
    rr_mult = pair_info.get('risk_reward', 1.5)
    sl_distance = max(atr * sl_mult, min_pips * pip_val)
    tp_distance = sl_distance * rr_mult

    quote_curr = pair_info.get('quote_currency', 'USD')
    asset_type = pair_info.get('asset_type', 'forex')
    leverage = pair_info.get('leverage', 25.0)
    decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)

    if quote_curr == 'JPY':
        pip_conv = 1.0
    elif quote_curr == 'CAD':
        pip_conv = 110.0
    elif quote_curr in ['USD', 'USDT']:
        pip_conv = 150.0  # 1 USD/USDT ≒ 150 JPY
    else:
        pip_conv = 150.0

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
    
    # SL distance in pips/points
    sl_pips = sl_distance / pip_val

    # Loss per unit in JPY
    loss_per_unit = sl_distance * pip_conv

    if asset_type == 'crypto':
        unit_step = pair_info.get('unit_step', 0.001)
        min_units = pair_info.get('min_units', 0.001)
        unit_name = pair_info.get('unit_name', 'Token')
        
        if loss_per_unit > 0:
            raw_units = max_loss_jpy / loss_per_unit
            recommended_units = round(int(raw_units / unit_step) * unit_step, 6)
            if recommended_units < min_units:
                recommended_units = min_units
        else:
            recommended_units = min_units

        required_margin = round((recommended_units * price * pip_conv) / leverage, 0)
        max_margin_allowed = account_balance * 0.70
        if required_margin > max_margin_allowed:
            scaling = max_margin_allowed / required_margin
            raw_units = recommended_units * scaling
            recommended_units = round(int(raw_units / unit_step) * unit_step, 6)
            if recommended_units < min_units:
                recommended_units = min_units
            required_margin = round((recommended_units * price * pip_conv) / leverage, 0)

        recommended_lots = recommended_units
        units_display = f"{recommended_units} {unit_name}"
        lots_display = f"{recommended_units} {unit_name}"
    elif asset_type == 'cfd':
        unit_step = pair_info.get('unit_step', 0.1)
        min_units = pair_info.get('min_units', 0.1)
        unit_name = pair_info.get('unit_name', '枚')

        if loss_per_unit > 0:
            raw_units = max_loss_jpy / loss_per_unit
            recommended_units = round(int(raw_units / unit_step) * unit_step, 2)
            if recommended_units < min_units:
                recommended_units = min_units
        else:
            recommended_units = min_units

        required_margin = round((recommended_units * price * pip_conv) / leverage, 0)
        max_margin_allowed = account_balance * 0.70
        if required_margin > max_margin_allowed:
            scaling = max_margin_allowed / required_margin
            raw_units = recommended_units * scaling
            recommended_units = round(int(raw_units / unit_step) * unit_step, 2)
            if recommended_units < min_units:
                recommended_units = min_units
            required_margin = round((recommended_units * price * pip_conv) / leverage, 0)

        recommended_lots = recommended_units
        units_display = f"{recommended_units} {unit_name}"
        lots_display = f"{recommended_units} {unit_name}"
    else:
        # Forex
        if loss_per_unit > 0:
            recommended_units = int(max_loss_jpy / loss_per_unit)
        else:
            recommended_units = 1000

        # Minimum 1,000 units (国内FXのミニロット 0.01 Lot = 1,000通貨単位)
        recommended_units = max(1000, (recommended_units // 1000) * 1000)
        required_margin = round((recommended_units * price * pip_conv) / leverage, 0)

        # Cap units if required margin exceeds 70% of balance (Leverage safety)
        max_margin_allowed = account_balance * 0.70
        if required_margin > max_margin_allowed:
            scaling = max_margin_allowed / required_margin
            recommended_units = max(1000, int((recommended_units * scaling) // 1000) * 1000)
            required_margin = round((recommended_units * price * pip_conv) / leverage, 0)

        recommended_lots = round(recommended_units / 100000.0, 3)
        units_display = f"{recommended_units:,} 通貨"
        lots_display = f"{recommended_lots} Lot"

    expected_profit_jpy = round(max_loss_jpy * rr_mult, 0)

    # Determine readable MACD status label
    if macd_bullish_cross:
        macd_status = "GC発生(初動上抜け)"
    elif macd_bearish_cross:
        macd_status = "DC発生(初動下抜け)"
    else:
        macd_status = "中立(クロス待ち)"

    return {
        'symbol': pair_symbol,
        'name': pair_info['name'],
        'asset_type': asset_type,
        'current_price': price,
        'bar_time': closed_bar_time,
        'action': action,
        'action_jp': action_jp,
        'confidence': confidence,
        'reasons': reasons,
        'indicators': {
            'rsi': round(rsi, 2),
            'rsi_4h': round(rsi_4h, 1) if rsi_4h is not None else None,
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
            'tp_pips': round(sl_pips * rr_mult, 1),
            'risk_reward_ratio': f'1 : {rr_mult}',
            'recommended_units': recommended_units,
            'recommended_lots': recommended_lots,
            'units_display': units_display,
            'lots_display': lots_display,
            'unit_name': pair_info.get('unit_name', '通貨'),
            'asset_type': asset_type,
            'leverage': leverage,
            'estimated_loss_jpy': max_loss_jpy,
            'estimated_profit_jpy': expected_profit_jpy,
            'required_margin_jpy': required_margin,
            'margin_usage_pct': round((required_margin / account_balance) * 100, 1),
            'effective_leverage': round((required_margin * leverage) / account_balance, 1)
        }
    }

def run_backtest(pair_symbol: str, timeframe: str = '1h', initial_balance: float = 100000.0, risk_pct: float = 1.5, lookback: int = 400, adx_threshold: float = None) -> dict:
    """
    Run backtest on historical data with the low-risk MACD/RSI strategy.
    """
    df = fetch_pair_data(pair_symbol, timeframe=timeframe, limit=lookback)
    df = compute_indicators(df)

    # 4H RSI alignment for anti-reversal filter
    if timeframe == '1h':
        try:
            df_4h = fetch_pair_data(pair_symbol, timeframe='4h', limit=max(60, lookback // 4 + 50))
            df_4h = compute_indicators(df_4h)
            df_4h_closed = df_4h[['rsi']].copy()
            df_4h_closed['closed_at'] = df_4h.index + pd.Timedelta(hours=4)
            df_4h_closed['closed_at'] = df_4h_closed['closed_at'].astype(df.index.dtype)
            df_4h_closed = df_4h_closed.rename(columns={'rsi': 'rsi_4h'})
            df_4h_closed = df_4h_closed.sort_values('closed_at')
            df_sorted = df.sort_index()
            merged = pd.merge_asof(df_sorted, df_4h_closed, left_index=True, right_on='closed_at', direction='backward')
            merged.index = df_sorted.index
            df = merged
        except Exception:
            df['rsi_4h'] = 50.0
    else:
        df['rsi_4h'] = 50.0

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']
    quote_curr = pair_info.get('quote_currency', 'USD')
    asset_type = pair_info.get('asset_type', 'forex')
    leverage = pair_info.get('leverage', 25.0)
    decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)

    if quote_curr == 'JPY':
        pip_conv = 1.0
    elif quote_curr == 'CAD':
        pip_conv = 110.0
    elif quote_curr in ['USD', 'USDT']:
        pip_conv = 150.0
    else:
        pip_conv = 150.0

    balance = initial_balance
    equity_curve = []
    trades = []
    active_position = None

    # Skip first 60 rows for indicator warmup
    for i in range(60, len(df)):
        current_bar = df.iloc[i]
        prev_bar = df.iloc[i - 1]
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

            target_adx = adx_threshold if adx_threshold is not None else pair_info.get('adx_threshold', 20.0)
            sl_mult = pair_info.get('sl_multiplier', 1.5)
            min_pips = pair_info.get('min_pips', 15)
            rr_mult = pair_info.get('risk_reward', 1.5)

            # 1. ADX Trend Filter (Avoid choppy range markets)
            has_trend_strength = (adx >= target_adx)

            # 2. MACD Golden/Dead Cross or Momentum
            # 2. MACD Fresh Golden/Dead Cross Only (初動厳選エントリー)
            macd_cross_up = (prev_macd <= prev_sig) and (macd > macd_sig)
            macd_cross_down = (prev_macd >= prev_sig) and (macd < macd_sig)

            # 3. Trend Alignment (長期トレンド傾き + 短中期EMA20/50整列)
            is_bull_trend = (c_price > ema_200 or c_price > ema_50) and (ema_slope >= -0.01) and (ema_20 >= ema_50)
            is_bear_trend = (c_price < ema_200 or c_price < ema_50) and (ema_slope <= 0.01) and (ema_20 <= ema_50)

            rsi_4h = float(current_bar['rsi_4h']) if 'rsi_4h' in current_bar and not pd.isna(current_bar['rsi_4h']) else 50.0
            pass_buy_4h = (rsi_4h < 70.0)
            pass_sell_4h = (rsi_4h > 30.0)

            # 4. Economic Calendar News Guard & S/R Proximity Guard
            is_news_risk, _ = check_economic_news_guard(current_bar.name, pair_symbol)
            pass_sr_buy, pass_sr_sell, _ = check_support_resistance_guard(df.iloc[:i+1], price, c_price, atr, pip_val)

            # Buy Signal: News Guard + ADX + Bull Trend + MACD Fresh Cross + RSI 40-62 + 4H RSI + S/R Guard
            if not is_news_risk and has_trend_strength and is_bull_trend and macd_cross_up and (40 <= rsi <= 62) and pass_buy_4h and pass_sr_buy:
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * rr_mult
                sl = price - sl_dist
                tp = price + tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv

                if asset_type == 'crypto':
                    unit_step = pair_info.get('unit_step', 0.001)
                    min_units = pair_info.get('min_units', 0.001)
                    if loss_per_u > 0:
                        units = round(int((max_loss / loss_per_u) / unit_step) * unit_step, 6)
                        if units < min_units:
                            units = min_units
                    else:
                        units = min_units
                    margin = (units * price * pip_conv) / leverage
                elif asset_type == 'cfd':
                    unit_step = pair_info.get('unit_step', 0.1)
                    min_units = pair_info.get('min_units', 0.1)
                    if loss_per_u > 0:
                        units = round(int((max_loss / loss_per_u) / unit_step) * unit_step, 2)
                        if units < min_units:
                            units = min_units
                    else:
                        units = min_units
                    margin = (units * price * pip_conv) / leverage
                else:
                    units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                    margin = (units * price * pip_conv) / leverage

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

            # Sell Signal: News Guard + ADX + Bear Trend + MACD Fresh Cross + RSI 38-60 + 4H RSI + S/R Guard
            elif not is_news_risk and has_trend_strength and is_bear_trend and macd_cross_down and (38 <= rsi <= 60) and pass_sell_4h and pass_sr_sell:
                sl_dist = max(atr * sl_mult, min_pips * pip_val)
                tp_dist = sl_dist * rr_mult
                sl = price + sl_dist
                tp = price - tp_dist

                max_loss = balance * (risk_pct / 100.0)
                loss_per_u = sl_dist * pip_conv

                if asset_type == 'crypto':
                    unit_step = pair_info.get('unit_step', 0.001)
                    min_units = pair_info.get('min_units', 0.001)
                    if loss_per_u > 0:
                        units = round(int((max_loss / loss_per_u) / unit_step) * unit_step, 6)
                        if units < min_units:
                            units = min_units
                    else:
                        units = min_units
                    margin = (units * price * pip_conv) / leverage
                elif asset_type == 'cfd':
                    unit_step = pair_info.get('unit_step', 0.1)
                    min_units = pair_info.get('min_units', 0.1)
                    if loss_per_u > 0:
                        units = round(int((max_loss / loss_per_u) / unit_step) * unit_step, 2)
                        if units < min_units:
                            units = min_units
                    else:
                        units = min_units
                    margin = (units * price * pip_conv) / leverage
                else:
                    units = max(1000, int((max_loss / loss_per_u) // 1000) * 1000)
                    margin = (units * price * pip_conv) / leverage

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
        'total_profit': round(total_profit, 1),
        'total_loss': round(total_loss, 1),
        'max_drawdown_pct': round(max_dd, 1),
        'trades': trades[-20:], # Last 20 trades for display
        'equity_curve': equity_curve[::max(1, len(equity_curve)//50)] # sample 50 points
    }
