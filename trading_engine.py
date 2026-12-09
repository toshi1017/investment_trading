"""
Trading Engine (FX / Crypto / CFD)
- Market data fetching (Yahoo Finance) with thread-safe, bar-aware caching
- Technical Analysis (MACD, RSI, EMA, ATR, Bollinger Bands, ADX, 4H RSI)
- Low-Risk Signal Generation (single shared rule set used by BOTH live signals and backtests)
- Lot Size & Risk Management (for 100,000 JPY initial capital, live JPY conversion rates)
- Historical Backtesting Engine (with spread / trading cost model)
"""

import json
import math
import os
import threading
import time
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytz
import ta
import yfinance as yf

from settings import BASE_DIR, get_logger

logger = get_logger('engine')

JST = pytz.timezone('Asia/Tokyo')
US_EASTERN = pytz.timezone('America/New_York')

DEFAULT_RISK_REWARD = 1.5
# Extra bars fetched before the analysed window so EMA200 / MACD / ADX are fully warmed up
WARMUP_BARS = 300
# Number of bars used for live signal analysis (must be > 200 + warmup margin for EMA200)
SIGNAL_BARS = 600
# Never slice fetched data below this many rows (protects indicator warmup for callers passing a small limit)
MIN_RETURN_BARS = 300

# Trend-slope tolerance & MACD momentum threshold, both normalised by ATR so they work for
# every price scale (EUR/USD 1.1 ~ BTC 100,000).
SLOPE_TOLERANCE_ATR = 0.05      # EMA50 3-bar slope >= -0.05 ATR is still treated as "not falling"
MACD_MOMENTUM_ATR = 0.015       # |MACD histogram| >= 1.5% of ATR required for STRONG signals
MIN_MACD_CROSS_ATR = 0.011      # ① Minimum |MACD histogram| for non-pullback crosses (rejects micro-cross noise)
MIN_MACD_PULLBACK_ATR = 0.0015  # ① Absolute minimum |MACD histogram| even on pullback bars
MAX_EMA20_CHASE_ATR = 1.02      # ② Reject chasing candle when close is already > 1.02 ATR beyond EMA20
MAX_OPPOSING_WICK_RATIO = 0.60  # Reject BUY if upper wick > 60% of bar range, or SELL if lower wick > 60%
MAX_ENTRY_DRIFT_ATR = 0.50      # Reject live signal if current price drifted > 0.5 ATR from closed signal bar

TIMEFRAME_DELTA = {
    '15m': pd.Timedelta(minutes=15),
    '1h': pd.Timedelta(hours=1),
    '4h': pd.Timedelta(hours=4),
    '1d': pd.Timedelta(days=1),
}

# Supported Currency Pairs & Crypto with Optimized Risk Profiles (Top 4 Forex + 4 Crypto + 6 CFD)
# - risk_reward : TP distance = SL distance x risk_reward
# - spread      : estimated round-trip trading cost in price units (backtest cost model, adjust to your broker)
# - spread_pct  : same as spread but as a fraction of price (crypto)
# - data_delay_min : Yahoo data delay (CME futures are ~10 min delayed) used for closed-bar detection
SUPPORTED_PAIRS = {
    # === FX (外国為替) バックテスト成績上位4銘柄（EUR/AUD, NZD/JPY, USD/JPY, GBP/USD） 最適化設定 ===
    'EUR/AUD': {'ticker': 'EURAUD=X', 'pip_value': 0.0001, 'quote_currency': 'AUD', 'base_currency': 'EUR', 'name': 'ユーロ/豪ドル', 'sl_multiplier': 1.8, 'min_pips': 15, 'adx_threshold': 24.0, 'risk_reward': 1.5, 'spread': 0.00014, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},
    'NZD/JPY': {'ticker': 'NZDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'NZD', 'name': 'NZドル/円', 'sl_multiplier': 2.0, 'min_pips': 20, 'adx_threshold': 20.0, 'risk_reward': 1.5, 'spread': 0.012, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'USD/JPY': {'ticker': 'USDJPY=X', 'pip_value': 0.01, 'quote_currency': 'JPY', 'base_currency': 'USD', 'name': '米ドル/円', 'sl_multiplier': 2.0, 'min_pips': 20, 'adx_threshold': 22.0, 'risk_reward': 1.8, 'spread': 0.003, 'asset_type': 'forex', 'decimals': 3, 'leverage': 25.0, 'unit_name': '通貨'},
    'GBP/USD': {'ticker': 'GBPUSD=X', 'pip_value': 0.0001, 'quote_currency': 'USD', 'base_currency': 'GBP', 'name': 'ポンド/米ドル', 'sl_multiplier': 2.0, 'min_pips': 15, 'adx_threshold': 22.0, 'risk_reward': 1.5, 'spread': 0.00010, 'asset_type': 'forex', 'decimals': 5, 'leverage': 25.0, 'unit_name': '通貨'},

    # === Crypto (暗号資産) バックテスト成績上位4銘柄（ADA, DOGE, SOL, XRP・アプローチA＋WRフィルター適用） ===
    'ADA/USDT': {'ticker': 'ADA-USD', 'pip_value': 0.0001, 'quote_currency': 'USDT', 'base_currency': 'ADA', 'name': 'エイダ/USDT', 'sl_multiplier': 2.0, 'min_pips': 0.005, 'adx_threshold': 25.0, 'risk_reward': 1.8, 'spread_pct': 0.001, 'asset_type': 'crypto', 'decimals': 4, 'leverage': 2.0, 'min_units': 1.0, 'unit_step': 1.0, 'unit_name': 'ADA', 'icon': 'fa-solid fa-layer-group', 'badge_color': '#3b82f6'},
    'DOGE/USDT': {'ticker': 'DOGE-USD', 'pip_value': 0.0001, 'quote_currency': 'USDT', 'base_currency': 'DOGE', 'name': 'ドージコイン/USDT', 'sl_multiplier': 2.0, 'min_pips': 0.002, 'adx_threshold': 23.0, 'risk_reward': 1.5, 'spread_pct': 0.001, 'asset_type': 'crypto', 'decimals': 4, 'leverage': 2.0, 'min_units': 10.0, 'unit_step': 10.0, 'unit_name': 'DOGE', 'icon': 'fa-solid fa-dog', 'badge_color': '#eab308'},
    'SOL/USDT': {'ticker': 'SOL-USD', 'pip_value': 0.01, 'quote_currency': 'USDT', 'base_currency': 'SOL', 'name': 'ソラナ/USDT', 'sl_multiplier': 2.0, 'min_pips': 0.5, 'adx_threshold': 23.0, 'risk_reward': 1.5, 'spread_pct': 0.001, 'asset_type': 'crypto', 'decimals': 2, 'leverage': 2.0, 'min_units': 0.01, 'unit_step': 0.01, 'unit_name': 'SOL', 'icon': 'fa-solid fa-bolt', 'badge_color': '#8b5cf6'},
    'XRP/USDT': {'ticker': 'XRP-USD', 'pip_value': 0.0001, 'quote_currency': 'USDT', 'base_currency': 'XRP', 'name': 'リップル/USDT', 'sl_multiplier': 2.5, 'min_pips': 0.01, 'adx_threshold': 26.0, 'risk_reward': 1.5, 'spread_pct': 0.001, 'asset_type': 'crypto', 'decimals': 4, 'leverage': 2.0, 'min_units': 1.0, 'unit_step': 1.0, 'unit_name': 'XRP', 'icon': 'fa-solid fa-xmark', 'badge_color': '#0ea5e9'},

    # === CFD (株価指数 & 商品) 高勝率厳選6銘柄（SILVER / US500 / US30 / BRENT / US100 / COPPER） ===
    'SILVER': {'ticker': 'SI=F', 'pip_value': 0.01, 'quote_currency': 'USD', 'base_currency': 'XAG', 'name': '銀 (Silver/XAG)', 'sl_multiplier': 2.0, 'min_pips': 20, 'adx_threshold': 18.0, 'risk_reward': 1.8, 'spread': 0.025, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 3, 'leverage': 20.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': 'oz', 'icon': 'fa-solid fa-gem', 'badge_color': '#94a3b8'},
    'US500': {'ticker': 'ES=F', 'pip_value': 0.25, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'S&P 500', 'sl_multiplier': 2.0, 'min_pips': 15, 'adx_threshold': 20.0, 'risk_reward': 1.8, 'spread': 0.5, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 2, 'leverage': 10.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': '枚', 'icon': 'fa-solid fa-arrow-trend-up', 'badge_color': '#3b82f6'},
    'US30': {'ticker': 'YM=F', 'pip_value': 1.0, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'NYダウ30', 'sl_multiplier': 1.8, 'min_pips': 30, 'adx_threshold': 20.0, 'risk_reward': 1.8, 'spread': 2.0, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 1, 'leverage': 10.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': '枚', 'icon': 'fa-solid fa-city', 'badge_color': '#0ea5e9'},
    'BRENT': {'ticker': 'BZ=F', 'pip_value': 0.01, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'ブレント原油', 'sl_multiplier': 2.2, 'min_pips': 20, 'adx_threshold': 18.0, 'risk_reward': 1.8, 'spread': 0.04, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 2, 'leverage': 20.0, 'min_units': 1.0, 'unit_step': 1.0, 'unit_name': 'バレル', 'icon': 'fa-solid fa-oil-can', 'badge_color': '#475569'},
    'US100': {'ticker': 'NQ=F', 'pip_value': 1.0, 'quote_currency': 'USD', 'base_currency': 'USD', 'name': 'ナスダック100', 'sl_multiplier': 2.2, 'min_pips': 25, 'adx_threshold': 18.0, 'risk_reward': 1.3, 'spread': 1.5, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 1, 'leverage': 10.0, 'min_units': 0.1, 'unit_step': 0.1, 'unit_name': '枚', 'icon': 'fa-solid fa-chart-line', 'badge_color': '#6366f1'},
    'COPPER': {'ticker': 'HG=F', 'pip_value': 0.0005, 'quote_currency': 'USD', 'base_currency': 'COPPER', 'name': '銅 (Copper先物)', 'sl_multiplier': 2.5, 'min_pips': 10, 'adx_threshold': 20.0, 'risk_reward': 1.3, 'spread': 0.003, 'data_delay_min': 10, 'asset_type': 'cfd', 'decimals': 4, 'leverage': 20.0, 'min_units': 10.0, 'unit_step': 10.0, 'unit_name': 'ポンド(lbs)', 'icon': 'fa-solid fa-cube', 'badge_color': '#b45309'},
}


# =============================================================================
# Market data (thread-safe, bar-boundary aware cache)
# =============================================================================
_DATA_CACHE = {}               # (ticker, period, interval) -> (fetched_ts, DataFrame)
_CACHE_TIMEOUT = 300           # seconds (5 minutes)
_FORCE_REFRESH_MIN_GAP = 30    # seconds; force_refresh will not re-download more often than this
_cache_lock = threading.Lock()
_key_locks = {}
_download_semaphore = threading.Semaphore(4)


def _cache_valid(fetched_ts: float, now_ts: float, interval: str) -> bool:
    """A cached download is valid for _CACHE_TIMEOUT seconds AND only within the same bar period,
    so a freshly closed bar is never hidden behind a stale cache entry."""
    if now_ts - fetched_ts >= _CACHE_TIMEOUT:
        return False
    step = {'15m': 900, '1h': 3600}.get(interval)
    if step and int(fetched_ts // step) != int(now_ts // step):
        return False
    return True


def _download(ticker: str, period: str, interval: str) -> pd.DataFrame:
    # yf.Ticker().history() is instance based (yf.download shares global state and is not thread-safe)
    with _download_semaphore:
        df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=True)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df[['Open', 'High', 'Low', 'Close', 'Volume']].dropna(subset=['Open', 'High', 'Low', 'Close'])
    if interval != '1d':
        # Normalise intraday timestamps to UTC (consistent 4h buckets / news-guard conversion)
        if df.index.tz is None:
            df.index = df.index.tz_localize('UTC')
        else:
            df.index = df.index.tz_convert('UTC')
    return df


def _get_raw(ticker: str, period: str, interval: str, force_refresh: bool = False) -> pd.DataFrame:
    key = (ticker, period, interval)
    with _cache_lock:
        lock = _key_locks.setdefault(key, threading.Lock())
    with lock:
        now_ts = time.time()
        with _cache_lock:
            entry = _DATA_CACHE.get(key)
        if entry is not None:
            age = now_ts - entry[0]
            if force_refresh and age < _FORCE_REFRESH_MIN_GAP:
                return entry[1]
            if not force_refresh and _cache_valid(entry[0], now_ts, interval):
                return entry[1]
        try:
            df = _download(ticker, period, interval)
        except Exception as e:
            logger.warning("Download failed for %s (%s/%s): %s", ticker, period, interval, e)
            df = pd.DataFrame()
        if df.empty:
            if entry is not None:
                logger.warning("Using stale cached data for %s (%s/%s)", ticker, period, interval)
                return entry[1]
            raise RuntimeError(f"Failed to fetch market data for {ticker}")
        if entry is not None and not entry[1].empty:
            prev_df = entry[1]
            missing_idx = prev_df.index.difference(df.index)
            if len(missing_idx) > 0:
                missing_bars = prev_df.loc[missing_idx]
                missing_bars = missing_bars[missing_bars.index >= df.index[0]]
                if not missing_bars.empty:
                    logger.info("Merged %d cached bars missing from fresh download for %s (%s/%s)",
                                len(missing_bars), ticker, period, interval)
                    df = pd.concat([df, missing_bars]).sort_index()
        with _cache_lock:
            _DATA_CACHE[key] = (now_ts, df)
        return df


def _period_for(timeframe: str, limit) -> tuple:
    """Map timeframe to yfinance period & interval based on requested number of bars."""
    if timeframe == '15m':
        return ('60d' if limit and limit > 600 else '15d'), '15m'
    if timeframe == '1h':
        if limit and limit > 5000:
            period = '730d'   # ~24 months (2 years)
        elif limit and limit > 2500:
            period = '365d'   # ~12 months (1 year)
        elif limit and limit > 750:
            period = '180d'   # ~6 months
        else:
            period = '60d'    # ~2 months
        return period, '1h'
    if timeframe == '4h':
        # yfinance doesn't have 4h interval natively, so we fetch 1h and resample
        if limit and limit > 2000:
            period = '730d'
        elif limit and limit > 1000:
            period = '365d'
        else:
            period = '180d'
        return period, '1h'
    if timeframe == '1d':
        if limit and limit > 1500:
            period = '10y'
        elif limit and limit > 500:
            period = '5y'
        elif limit and limit > 250:
            period = '2y'
        else:
            period = '1y'
        return period, '1d'
    return '60d', '1h'


def fetch_pair_data(pair_symbol: str, timeframe: str = '1h', limit: int = 250, force_refresh: bool = False) -> pd.DataFrame:
    """
    Fetch OHLCV data from Yahoo Finance.
    Timeframes: '15m', '1h', '4h', '1d'
    Returns at least MIN_RETURN_BARS rows (when available) so indicators can warm up.
    """
    pair_info = SUPPORTED_PAIRS.get(pair_symbol)
    if not pair_info:
        raise ValueError(f"Unsupported pair: {pair_symbol}")

    period, interval = _period_for(timeframe, limit)
    df = _get_raw(pair_info['ticker'], period, interval, force_refresh=force_refresh)

    if timeframe == '4h':
        df = df.resample('4h').agg({
            'Open': 'first',
            'High': 'max',
            'Low': 'min',
            'Close': 'last',
            'Volume': 'sum'
        }).dropna()

    keep = max(int(limit), MIN_RETURN_BARS) if limit else None
    if keep is not None and len(df) > keep:
        df = df.iloc[-keep:]
    return df.copy()


# ----------------------------------------------------------------------------
# JPY conversion rates (live, cached)
# ----------------------------------------------------------------------------
_JPY_RATE_TICKERS = {'USD': 'USDJPY=X', 'USDT': 'USDJPY=X', 'CAD': 'CADJPY=X', 'EUR': 'EURJPY=X', 'GBP': 'GBPJPY=X', 'AUD': 'AUDJPY=X'}
_FALLBACK_JPY_RATES = {'USD': 150.0, 'USDT': 150.0, 'CAD': 110.0, 'EUR': 160.0, 'GBP': 190.0, 'AUD': 100.0}


def get_jpy_rate(quote_currency: str) -> float:
    """Return the current price of 1 unit of `quote_currency` in JPY (falls back to a static rate)."""
    quote_currency = (quote_currency or 'USD').upper()
    if quote_currency == 'JPY':
        return 1.0
    ticker = _JPY_RATE_TICKERS.get(quote_currency)
    fallback = _FALLBACK_JPY_RATES.get(quote_currency, 150.0)
    if not ticker:
        return fallback
    try:
        df = _get_raw(ticker, '5d', '1h')
        rate = float(df['Close'].iloc[-1])
        if rate > 0 and not math.isnan(rate):
            return rate
    except Exception as e:
        logger.warning("JPY rate fetch failed for %s, using fallback %.1f: %s", quote_currency, fallback, e)
    return fallback


# =============================================================================
# Indicators
# =============================================================================
def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Calculate Technical Indicators:
    - EMA 20, 50, 200
    - MACD (12, 26, 9)
    - RSI (14)
    - ATR (14)
    - Bollinger Bands (20, 2)
    - ADX (14), EMA50 slope
    """
    df = df.copy()

    # EMAs (EMA200 needs >= 200 bars; callers fetch SIGNAL_BARS / WARMUP_BARS to guarantee this)
    df['ema_20'] = ta.trend.EMAIndicator(df['Close'], window=20).ema_indicator()
    df['ema_50'] = ta.trend.EMAIndicator(df['Close'], window=50).ema_indicator()
    df['ema_200'] = ta.trend.EMAIndicator(df['Close'], window=200).ema_indicator()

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

    # KDJ (9, 3, 3) - short-term stochastic momentum alignment (used for Forex filter)
    low_9 = df['Low'].rolling(window=9, min_periods=3).min()
    high_9 = df['High'].rolling(window=9, min_periods=3).max()
    denom_9 = (high_9 - low_9).replace(0, np.nan)
    rsv_9 = ((df['Close'] - low_9) / denom_9 * 100.0).fillna(50.0)
    df['kdj_k'] = rsv_9.ewm(alpha=1.0 / 3.0, adjust=False).mean()
    df['kdj_d'] = df['kdj_k'].ewm(alpha=1.0 / 3.0, adjust=False).mean()
    df['kdj_j'] = 3.0 * df['kdj_k'] - 2.0 * df['kdj_d']

    # Williams %R (14) - range position [-100, 0] (used for Crypto momentum filter)
    high_14 = df['High'].rolling(window=14, min_periods=3).max()
    low_14 = df['Low'].rolling(window=14, min_periods=3).min()
    denom_14 = (high_14 - low_14).replace(0, np.nan)
    df['wr_14'] = ((high_14 - df['Close']) / denom_14 * -100.0).fillna(-50.0)

    return df


def add_htf_rsi(df: pd.DataFrame, timeframe: str = '1h') -> pd.DataFrame:
    """
    Add higher-timeframe (4H) anti-reversal columns aligned to each 1H/15m bar's close time
    with zero look-ahead:
    - 'rsi_4h'            : RSI(14) of the latest 4H bar that had CLOSED by the bar's close
    - 'macd_hist_4h'      : causal 4H MACD histogram at the bar's close (closed 4H state + current close)
    - 'macd_hist_diff_4h' : change in 4H MACD histogram vs the previous closed 4H bar
    - 'body_4h'           : causal 4H candle body (current Close minus current 4H bucket's Open)
    """
    df = df.copy()
    if timeframe not in ('15m', '1h') or len(df) < 4 * 20:
        df['rsi_4h'] = np.nan
        df['macd_hist_4h'] = np.nan
        df['macd_hist_diff_4h'] = np.nan
        df['body_4h'] = np.nan
        return df
    ohlc = df[['Open', 'High', 'Low', 'Close']].resample('4h').agg(
        {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'}).dropna()
    rsi_4h = ta.momentum.RSIIndicator(ohlc['Close'], window=14).rsi()
    closed_at = ohlc.index + pd.Timedelta(hours=4)
    closed_rsi = pd.Series(rsi_4h.values, index=closed_at).dropna()
    bar_close_times = df.index + TIMEFRAME_DELTA[timeframe]
    if closed_rsi.empty:
        df['rsi_4h'] = np.nan
        df['macd_hist_4h'] = np.nan
        df['macd_hist_diff_4h'] = np.nan
        df['body_4h'] = np.nan
        return df
    df['rsi_4h'] = closed_rsi.reindex(bar_close_times, method='ffill').values

    # Causal 4H candle body & 4H MACD histogram at each bar close (no look-ahead)
    bucket_start = df.index.floor('4h')
    first_open = df.groupby(bucket_start)['Open'].transform('first')
    df['body_4h'] = df['Close'] - first_open

    ema12_4h = ta.trend.EMAIndicator(ohlc['Close'], window=12).ema_indicator()
    ema26_4h = ta.trend.EMAIndicator(ohlc['Close'], window=26).ema_indicator()
    macd_4h = ema12_4h - ema26_4h
    sig_4h = ta.trend.EMAIndicator(macd_4h, window=9).ema_indicator()

    prev_e12 = pd.Series(ema12_4h.values, index=closed_at).reindex(bucket_start, method='ffill').values
    prev_e26 = pd.Series(ema26_4h.values, index=closed_at).reindex(bucket_start, method='ffill').values
    prev_sig = pd.Series(sig_4h.values, index=closed_at).reindex(bucket_start, method='ffill').values
    prev_hist = (prev_e12 - prev_e26) - prev_sig

    a12, a26, a9 = 2.0 / 13.0, 2.0 / 27.0, 2.0 / 10.0
    c_now = df['Close'].to_numpy(dtype=float)
    f4_e12 = a12 * c_now + (1.0 - a12) * prev_e12
    f4_e26 = a26 * c_now + (1.0 - a26) * prev_e26
    f4_macd = f4_e12 - f4_e26
    f4_sig = a9 * f4_macd + (1.0 - a9) * prev_sig
    f4_hist = f4_macd - f4_sig

    df['macd_hist_4h'] = f4_hist
    df['macd_hist_diff_4h'] = f4_hist - prev_hist
    return df


def get_signal_data(pair_symbol: str, timeframe: str = '1h', force_refresh: bool = False) -> pd.DataFrame:
    """Fetch enough history and compute every indicator needed by analyze_low_risk_signal()."""
    df = fetch_pair_data(pair_symbol, timeframe=timeframe, limit=SIGNAL_BARS, force_refresh=force_refresh)
    df = compute_indicators(df)
    return add_htf_rsi(df, timeframe)


def get_closed_bar_index(df: pd.DataFrame, timeframe: str = '1h', now=None, data_delay_min: float = 0) -> int:
    """
    Return the positional index of the latest CLOSED bar.
    The last row is only treated as closed if its period has fully ended (plus the data-feed delay);
    this avoids judging on a forming bar AND avoids skipping a bar when the market is closed (weekends).
    """
    if len(df) < 2:
        return len(df) - 1
    delta = TIMEFRAME_DELTA.get(timeframe, pd.Timedelta(hours=1))
    last_start = df.index[-1]
    if not isinstance(last_start, pd.Timestamp):
        return len(df) - 2
    if last_start.tzinfo is None:
        last_start = last_start.tz_localize('UTC')
    now_ts = pd.Timestamp.now(tz='UTC') if now is None else pd.Timestamp(now)
    if now_ts.tzinfo is None:
        now_ts = now_ts.tz_localize('UTC')
    if last_start + delta + pd.Timedelta(minutes=data_delay_min) <= now_ts:
        return len(df) - 1
    return len(df) - 2


# =============================================================================
# Guards
# =============================================================================
ECONOMIC_CALENDAR_FILE = os.path.join(BASE_DIR, 'economic_calendar.json')
_calendar_cache = {'mtime': None, 'data': {'events': [], 'heuristics': {}}}
_calendar_lock = threading.Lock()


def _load_calendar() -> dict:
    """Load user-maintained economic_calendar.json (cached, reloaded when the file changes)."""
    try:
        mtime = os.path.getmtime(ECONOMIC_CALENDAR_FILE)
    except OSError:
        return {'events': [], 'heuristics': {}}
    with _calendar_lock:
        if _calendar_cache['mtime'] != mtime:
            try:
                with open(ECONOMIC_CALENDAR_FILE, 'r', encoding='utf-8') as f:
                    raw = json.load(f)
                events = []
                for ev in raw.get('events', []):
                    try:
                        ts = pd.Timestamp(ev['datetime'])
                        if ts.tzinfo is None:
                            ts = ts.tz_localize(JST)
                        events.append({
                            'name': ev.get('name', '重要指標'),
                            'time': ts.tz_convert('UTC'),
                            'currencies': [c.upper() for c in ev.get('currencies', ['USD'])],
                            'before': pd.Timedelta(minutes=ev.get('before_min', 60)),
                            'after': pd.Timedelta(minutes=ev.get('after_min', 90)),
                        })
                    except Exception as e:
                        logger.warning("Invalid calendar event %s: %s", ev, e)
                _calendar_cache['data'] = {'events': events, 'heuristics': raw.get('heuristics', {})}
                _calendar_cache['mtime'] = mtime
            except Exception as e:
                logger.warning("Failed to load economic calendar: %s", e)
        return _calendar_cache['data']


def _to_utc_timestamp(dt):
    if dt is None:
        return None
    try:
        ts = pd.Timestamp(dt)
    except Exception:
        return None
    if ts.tzinfo is None:
        ts = ts.tz_localize(JST)  # naive datetimes are interpreted as JST (legacy behaviour)
    return ts.tz_convert('UTC')


def _in_window(now_utc, event_utc, before: pd.Timedelta, after: pd.Timedelta) -> bool:
    return (event_utc - before) <= now_utc <= (event_utc + after)


def check_economic_news_guard(dt, pair_symbol: str, asset_type: str = None, calendar: dict = None) -> tuple:
    """
    Check if the given datetime (the decision time) falls into a high-risk window.
    1. Events listed in economic_calendar.json (FOMC, BOJ, CPI etc. — exact dates)
    2. Heuristics (toggle in economic_calendar.json "heuristics"):
       - US NFP: 1st Friday 08:30 New York time (DST aware -> 21:30 / 22:30 JST)
       - US CPI: weekdays on days 10-15, 08:30 New York time
       - RBA   : 1st Tuesday 13:00-15:30 JST (AUD pairs only)
    3. Weekend close / Monday open (FX & CFD only — crypto trades 24/7)
    """
    now_utc = _to_utc_timestamp(dt)
    if now_utc is None:
        return False, ""

    pair_info = SUPPORTED_PAIRS.get(pair_symbol, {})
    asset_type = asset_type or pair_info.get('asset_type', 'forex')
    pair_currencies = {pair_info.get('base_currency', ''), pair_info.get('quote_currency', '')}
    if 'USDT' in pair_currencies:
        pair_currencies.add('USD')

    if calendar is None:
        calendar = _load_calendar()
    heuristics = {'nfp': True, 'us_cpi': True, 'rba': True}
    heuristics.update(calendar.get('heuristics', {}))

    # 1. Explicit calendar events (USD events affect every market through risk sentiment)
    for ev in calendar.get('events', []):
        if 'USD' in ev['currencies'] or 'ALL' in ev['currencies'] or pair_currencies & set(ev['currencies']):
            if _in_window(now_utc, ev['time'], ev['before'], ev['after']):
                ev_jst = ev['time'].tz_convert(JST).strftime('%m/%d %H:%M')
                return True, f"【重要指標警戒】{ev['name']}（{ev_jst} JST発表）の前後のため、急変動・スプレッド拡大リスクを避けて新規エントリーを見送ります"

    ny = now_utc.tz_convert(US_EASTERN)
    jst = now_utc.tz_convert(JST)

    # 2a. US NFP - first Friday of the month, 08:30 ET (window -150min / +120min)
    if heuristics.get('nfp', True) and ny.weekday() == 4 and ny.day <= 7:
        release = US_EASTERN.localize(datetime(ny.year, ny.month, ny.day, 8, 30)).astimezone(pytz.UTC)
        if _in_window(now_utc, pd.Timestamp(release), pd.Timedelta(minutes=150), pd.Timedelta(minutes=120)):
            rel_jst = pd.Timestamp(release).tz_convert(JST).strftime('%H:%M')
            return True, f"【超重要指標警戒】米雇用統計（第1金曜 {rel_jst} JST発表）の警戒時間帯です。急変動・スプレッド拡大・ダマシリスクを避けるため新規エントリーを完全抑止します"

    # 2b. US CPI - mid-month weekday, 08:30 ET (window -60min / +90min)
    if heuristics.get('us_cpi', True) and ny.weekday() in (1, 2, 3, 4) and 10 <= ny.day <= 15:
        release = US_EASTERN.localize(datetime(ny.year, ny.month, ny.day, 8, 30)).astimezone(pytz.UTC)
        if _in_window(now_utc, pd.Timestamp(release), pd.Timedelta(minutes=60), pd.Timedelta(minutes=90)):
            return True, "【超重要指標警戒】米CPI（消費者物価指数）発表前後の可能性があるため、突発的な急変動リスクを避けて見送ります"

    # 2c. RBA - 1st Tuesday 13:00-15:59 JST (AUD pairs only)
    if heuristics.get('rba', True) and 'AUD' in pair_currencies and jst.weekday() == 1 and jst.day <= 7 and 13 <= jst.hour <= 15:
        return True, "【豪中銀(RBA)金利発表警戒】豪中銀の政策金利発表前後のため、豪ドル関連の急変動を避けて見送ります"

    # 3. Weekend close / Monday open / Daily rollover & maintenance risk (not applicable to 24/7 crypto markets)
    if asset_type != 'crypto':
        wd, hour, minute = jst.weekday(), jst.hour, jst.minute
        if wd == 4 and hour == 23 and minute >= 30:
            return True, "【週末クローズ警戒】金曜深夜〜週末クローズ直前のため、週明けの窓開け（ギャップ）や流動性低下リスクを避けて見送ります"
        if wd == 5:
            return True, "【週末クローズ警戒】土曜早朝の週末クローズ直前・市場休止中のため見送ります"
        if wd == 0 and hour < 7:
            return True, "【週初オープン警戒】月曜早朝の低流動性・スプレッド拡大リスクを避けて見送ります"
        if wd in (1, 2, 3, 4) and ny.hour == 17:
            return True, "【早朝ロールオーバー・市場メンテ警戒】NYクローズ〜早朝ロールオーバー時間帯（スプレッド急拡大・CME休場）のため見送ります"

    return False, ""


def check_support_resistance_guard(df: pd.DataFrame, price: float, c_close: float, atr: float, pip_val: float,
                                   closed_idx: int = None, decimals: int = 3) -> tuple:
    """
    Check if price is too close to recent session support/resistance.
    Prevents buying right into resistance or selling right into support.
    The S/R range is taken from the ~14 bars BEFORE the closed signal bar.
    Returns:
        (pass_buy, pass_sell, warning_reason)  # warning_reason = buy warning or sell warning
    """
    pass_buy, pass_sell, buy_warn, sell_warn = check_support_resistance_detail(
        df, price, c_close, atr, pip_val, closed_idx, decimals)
    return pass_buy, pass_sell, (buy_warn or sell_warn)


def check_support_resistance_detail(df, price, c_close, atr, pip_val, closed_idx=None, decimals=3):
    ci = (len(df) - 2) if closed_idx is None else closed_idx
    if ci < 16:
        return True, True, "", ""

    lookback = min(14, ci)
    window = df.iloc[ci - lookback:ci]
    recent_low = float(window['Low'].min())
    recent_high = float(window['High'].max())

    # Safety buffer: 0.75 * ATR or 15 pips
    buffer = max(atr * 0.75, 15 * pip_val)
    breakout_margin = atr * 0.25

    pass_buy, pass_sell = True, True
    buy_warn, sell_warn = "", ""

    # SELL near Support: sitting right above recent_low without a decisive breakdown -> bounce / bear trap risk
    c_near_sup = (recent_low - breakout_margin) <= c_close <= (recent_low + buffer)
    p_near_sup = (recent_low - breakout_margin) <= price <= (recent_low + buffer)
    near_support = c_near_sup or p_near_sup
    if near_support:
        pass_sell = False
        ref_p = c_close if c_near_sup else price
        dist_pips = (ref_p - recent_low) / pip_val
        sell_warn = f"【サポート接近警戒】直近安値支持線（{recent_low:.{decimals}f}付近、距離{dist_pips:.1f}pips）に近接。底値反発（バウンス）リスクが高いため売り見送り（安値売り掴み防止）"

    # BUY near Resistance: sitting right below recent_high without a decisive breakout -> pullback / bull trap risk
    c_near_res = (recent_high - buffer) <= c_close <= (recent_high + breakout_margin)
    p_near_res = (recent_high - buffer) <= price <= (recent_high + breakout_margin)
    near_resistance = c_near_res or p_near_res
    if near_resistance:
        pass_buy = False
        ref_p = c_close if c_near_res else price
        dist_pips = (recent_high - ref_p) / pip_val
        buy_warn = f"【レジスタンス接近警戒】直近高値抵抗線（{recent_high:.{decimals}f}付近、距離{dist_pips:.1f}pips）に近接。天井反落リスクが高いため買い見送り（高値買い掴み防止）"

    return pass_buy, pass_sell, buy_warn, sell_warn


# =============================================================================
# Shared signal rules (used by BOTH live analysis and backtest)
# =============================================================================
def _f(val, default=None):
    try:
        v = float(val)
        return default if math.isnan(v) else v
    except (TypeError, ValueError):
        return default


def evaluate_signal_conditions(df: pd.DataFrame, ci: int, pair_symbol: str, decision_time=None,
                               live_price: float = None, rsi_4h: float = None, adx_threshold: float = None) -> dict:
    """
    Evaluate the low-risk entry rules on closed bar `ci`.
    Gates: News Filter -> ADX -> Trend (EMA200/EMA50/EMA20 + ATR-normalised slope) -> MACD fresh cross (<=2 bars)
           -> RSI zone -> 4H RSI anti-reversal -> Support/Resistance proximity -> STRONG grade checks.
    Returns a dict containing the action and every intermediate value (for explanations).
    """
    pair_info = SUPPORTED_PAIRS[pair_symbol]
    pip_val = pair_info['pip_value']
    decimals = pair_info.get('decimals', 3)
    asset_type = pair_info.get('asset_type', 'forex')
    adx_th = adx_threshold if adx_threshold is not None else pair_info.get('adx_threshold', 20.0)
    if asset_type == 'crypto' and adx_threshold is None:
        adx_th = max(adx_th, 23.0)

    row, prev, prev2 = df.iloc[ci], df.iloc[ci - 1], df.iloc[ci - 2]
    c_close = float(row['Close'])
    c_open = _f(row.get('Open'), c_close)
    c_high = _f(row.get('High'), c_close)
    c_low = _f(row.get('Low'), c_close)
    price = float(live_price) if live_price is not None else c_close

    ema_20 = _f(row['ema_20'], c_close)
    ema_50 = _f(row['ema_50'], c_close)
    ema_200 = _f(row['ema_200'])
    has_ema200 = ema_200 is not None

    macd, macd_sig, macd_hist = _f(row['macd_line'], 0.0), _f(row['macd_signal'], 0.0), _f(row['macd_hist'], 0.0)
    prev_macd, prev_sig, prev_hist = _f(prev['macd_line'], 0.0), _f(prev['macd_signal'], 0.0), _f(prev['macd_hist'], 0.0)
    prev2_macd, prev2_sig = _f(prev2['macd_line'], 0.0), _f(prev2['macd_signal'], 0.0)

    rsi = _f(row['rsi'], 50.0)
    atr = _f(row['atr'], price * 0.005)
    prev_atr = _f(prev.get('atr'), atr)
    adx = _f(row['adx'], 25.0)
    ema_slope = _f(row['ema_50_slope'], 0.0)
    slope_norm = (ema_slope / atr) if atr > 0 else 0.0

    if rsi_4h is None and 'rsi_4h' in df.columns:
        rsi_4h = _f(row['rsi_4h'])
    macd_hist_4h = _f(row.get('macd_hist_4h')) if 'macd_hist_4h' in df.columns else None
    macd_hist_diff_4h = _f(row.get('macd_hist_diff_4h')) if 'macd_hist_diff_4h' in df.columns else None
    body_4h = _f(row.get('body_4h')) if 'body_4h' in df.columns else None

    # 1. ADX trend strength
    has_trend_strength = adx >= adx_th

    # 2. MACD fresh cross (this bar or the previous bar) + ③ Delayed cross reversal guard
    gc_now = (prev_macd <= prev_sig) and (macd > macd_sig)
    gc_prev_raw = (prev2_macd <= prev2_sig) and (prev_macd > prev_sig) and (macd > macd_sig)
    dc_now = (prev_macd >= prev_sig) and (macd < macd_sig)
    dc_prev_raw = (prev2_macd >= prev2_sig) and (prev_macd < prev_sig) and (macd < macd_sig)

    # Approach A (Crypto): 1st-bar cross requires ATR volatility expansion + ADX >= 25
    # to filter out single-bar fakeouts and weekend/late-night low-volatility crosses.
    if asset_type == 'crypto':
        if not (atr > prev_atr and adx >= 25.0):
            gc_now = False
            dc_now = False

    # ③ Reject 1-bar delayed cross if the bar broke back across EMA20 or MACD histogram collapsed (< 30% of prev bar)
    gc_prev = gc_prev_raw and not (c_close < ema_20 or macd_hist < prev_hist * 0.30)
    dc_prev = dc_prev_raw and not (c_close > ema_20 or abs(macd_hist) < abs(prev_hist) * 0.30)
    macd_bullish_cross = gc_now or gc_prev
    macd_bearish_cross = dc_now or dc_prev

    # 3. Trend alignment (requires a valid EMA200)
    ema_aligned_bull = ema_20 >= ema_50
    ema_aligned_bear = ema_20 <= ema_50
    if has_ema200:
        is_strong_uptrend = (c_close > ema_50) and (ema_50 > ema_200) and (c_close > ema_200) and (slope_norm > 0) and ema_aligned_bull
        is_uptrend = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (slope_norm >= -SLOPE_TOLERANCE_ATR) and ema_aligned_bull
        is_strong_downtrend = (c_close < ema_50) and (ema_50 < ema_200) and (c_close < ema_200) and (slope_norm < 0) and ema_aligned_bear
        is_downtrend = (c_close < ema_200 or (c_close < ema_50 and ema_50 <= ema_200)) and (slope_norm <= SLOPE_TOLERANCE_ATR) and ema_aligned_bear
    else:
        is_strong_uptrend = is_uptrend = is_strong_downtrend = is_downtrend = False

    # 4. RSI zones
    rsi_safe_buy = 40.0 <= rsi <= 62.0
    rsi_safe_sell = 38.0 <= rsi <= 60.0
    rsi_sweet = 42.0 <= rsi <= 58.0

    # 5. Higher-Timeframe (4H) anti-reversal & opposing momentum guard
    #    - For SELL: block if 4H RSI is in oversold rebound zone (<= 36), OR 4H MACD is bullish with
    #      rising momentum/bullish 4H candle, OR 4H candle is rebounding (> 0.1 ATR) with rising 4H MACD histogram.
    #    - For BUY : block if 4H RSI is in overbought pullback zone (>= 64), OR 4H MACD is bearish with
    #      falling momentum/bearish 4H candle, OR 4H candle is pulling back (< -0.1 ATR) with falling 4H MACD histogram.
    #    - Approach A (Crypto): require 4H MACD histogram sign alignment (macd_hist_4h > 0 for BUY, < 0 for SELL).
    pass_4h_buy = True
    pass_4h_sell = True
    htf_buy_warn = ""
    htf_sell_warn = ""

    if rsi_4h is not None and rsi_4h >= 64.0:
        pass_4h_buy = False
        htf_buy_warn = f"【上位足過熱警戒】4時間足RSI({rsi_4h:.1f} >= 64)が高値警戒水準のため、天井掴み・反落リスクを警戒し買い見送り"
    elif asset_type == 'crypto' and macd_hist_4h is not None and macd_hist_4h <= 0:
        pass_4h_buy = False
        htf_buy_warn = f"【上位足下落警戒】1時間足は買い判定ですが、4時間足MACDヒストグラム({macd_hist_4h:+.4f})がプラス圏に浮上していないため買い見送り"
    elif macd_hist_4h is not None and macd_hist_diff_4h is not None and body_4h is not None:
        if macd_hist_4h < 0 and (body_4h < 0 or macd_hist_diff_4h < 0):
            pass_4h_buy = False
            htf_buy_warn = f"【上位足下落警戒】1時間足は買い判定ですが、4時間足MACDヒストグラム({macd_hist_4h:+.4f})がマイナス圏で下落圧力が残っているため買い見送り"
        elif body_4h < -0.10 * atr and macd_hist_diff_4h < 0:
            pass_4h_buy = False
            htf_buy_warn = "【上位足反落警戒】1時間足は買い判定ですが、4時間足が陰線かつMACDモメンタムが減速中のため買い見送り"

    if rsi_4h is not None and rsi_4h <= 36.0:
        pass_4h_sell = False
        htf_sell_warn = f"【上位足底値・反発警戒】1時間足は売り判定ですが、4時間足RSI({rsi_4h:.1f} <= 36)が底値反発圏にあり上昇転化の可能性が高いため売り見送り"
    elif asset_type == 'crypto' and macd_hist_4h is not None and macd_hist_4h >= 0:
        pass_4h_sell = False
        htf_sell_warn = f"【上位足上昇警戒】1時間足は売り判定ですが、4時間足MACDヒストグラム({macd_hist_4h:+.4f})がマイナス圏に沈んでいないため売り見送り"
    elif macd_hist_4h is not None and macd_hist_diff_4h is not None and body_4h is not None:
        if macd_hist_4h > 0 and (body_4h > 0 or macd_hist_diff_4h > 0):
            pass_4h_sell = False
            htf_sell_warn = f"【上位足上昇警戒】1時間足は売り判定ですが、4時間足MACDがゴールデンクロス圏(hist={macd_hist_4h:+.2f})で上昇の可能性があるため売り見送り"
        elif body_4h > 0.10 * atr and macd_hist_diff_4h > 0:
            pass_4h_sell = False
            htf_sell_warn = "【上位足反発警戒】1時間足は売り判定ですが、4時間足が陽線反発かつMACDモメンタムが改善中のため売り見送り"

    # 6. News guard (decision time) & S/R guard
    is_news_risk, news_reason = check_economic_news_guard(decision_time, pair_symbol, pair_info.get('asset_type'))
    pass_sr_buy, pass_sr_sell, sr_buy_warn, sr_sell_warn = check_support_resistance_detail(
        df, price, c_close, atr, pip_val, closed_idx=ci, decimals=decimals)

    # 7. Candle wick filter (reject pin-bars / spike rejection wicks > 60% opposing the trade)
    bar_range = c_high - c_low
    if bar_range > 0:
        upper_wick_ratio = (c_high - max(c_open, c_close)) / bar_range
        lower_wick_ratio = (min(c_open, c_close) - c_low) / bar_range
    else:
        upper_wick_ratio = lower_wick_ratio = 0.0
    pass_wick_buy = upper_wick_ratio <= MAX_OPPOSING_WICK_RATIO
    pass_wick_sell = lower_wick_ratio <= MAX_OPPOSING_WICK_RATIO

    # 8. Live entry drift guard (reject delayed signals when current price drifted > 0.5 ATR from signal bar close)
    drift = price - c_close
    drift_atr = (abs(drift) / atr) if atr > 0 else 0.0
    pass_drift = drift_atr <= MAX_ENTRY_DRIFT_ATR
    drift_warn = ""
    if not pass_drift:
        drift_pips = abs(drift) / pip_val if pip_val > 0 else 0.0
        if drift > 0:
            drift_warn = f"【初動乖離警戒】確定足終値({c_close:.{decimals}f})から現在レートが+{drift_pips:.1f}pips（{drift_atr:.2f}ATR）乖離しており、高値掴み・逆行リスクを避けるため見送り"
        else:
            drift_warn = f"【初動乖離警戒】確定足終値({c_close:.{decimals}f})から現在レートが-{drift_pips:.1f}pips（{drift_atr:.2f}ATR）乖離しており、安値売り・逆行リスクを避けるため見送り"

    # 9. MACD momentum (ATR-normalised) & ① Micro-cross noise filter & ② EMA20 overextension chasing guard
    has_macd_momentum = abs(macd_hist) >= atr * MACD_MOMENTUM_ATR
    is_pullback_buy = (c_close < c_open - 0.20 * atr) and (c_close >= ema_20)
    is_pullback_sell = (c_close > c_open + 0.20 * atr) and (c_close <= ema_20)
    min_req_buy = MIN_MACD_PULLBACK_ATR if is_pullback_buy else MIN_MACD_CROSS_ATR
    min_req_sell = MIN_MACD_PULLBACK_ATR if is_pullback_sell else MIN_MACD_CROSS_ATR
    pass_macd_strength_buy = (abs(macd_hist) >= atr * MIN_MACD_PULLBACK_ATR) and (abs(macd_hist) >= atr * min_req_buy)
    pass_macd_strength_sell = (abs(macd_hist) >= atr * MIN_MACD_PULLBACK_ATR) and (abs(macd_hist) >= atr * min_req_sell)

    ema20_dist_buy_atr = ((c_close - ema_20) / atr) if atr > 0 else 0.0
    ema20_dist_sell_atr = ((ema_20 - c_close) / atr) if atr > 0 else 0.0
    pass_ema20_chase_buy = not (ema20_dist_buy_atr > MAX_EMA20_CHASE_ATR and c_close > c_open)
    pass_ema20_chase_sell = not (ema20_dist_sell_atr > MAX_EMA20_CHASE_ATR and c_close < c_open)

    # 10. Market-specific oscillator filters:
    #     - Forex : KDJ(9,3,3) direction alignment (BUY: K >= D, SELL: K <= D)
    #     - Crypto: Williams %R(14) momentum confirmation (BUY: WR >= -60, SELL: WR <= -40)
    #     - CFD   : No extra oscillator restriction (preserves strong trend breakouts)
    kdj_k = _f(row.get('kdj_k')) if 'kdj_k' in df.columns else None
    kdj_d = _f(row.get('kdj_d')) if 'kdj_d' in df.columns else None
    kdj_j = _f(row.get('kdj_j')) if 'kdj_j' in df.columns else None
    wr_14 = _f(row.get('wr_14')) if 'wr_14' in df.columns else None

    if asset_type == 'forex' and kdj_k is not None and kdj_d is not None:
        pass_kdj_buy = kdj_k >= kdj_d
        pass_kdj_sell = kdj_k <= kdj_d
    else:
        pass_kdj_buy = pass_kdj_sell = True

    if asset_type == 'crypto' and wr_14 is not None:
        pass_wr_buy = wr_14 >= -60.0
        pass_wr_sell = wr_14 <= -40.0
    else:
        pass_wr_buy = pass_wr_sell = True

    action, block = 'NEUTRAL', None
    if is_news_risk:
        block = 'news'
    elif has_trend_strength and is_uptrend and macd_bullish_cross and rsi_safe_buy:
        if not pass_wick_buy:
            block = 'wick_buy'
        elif not pass_macd_strength_buy:
            block = 'weak_macd_buy'
        elif not pass_ema20_chase_buy:
            block = 'chase_buy'
        elif not pass_kdj_buy:
            block = 'kdj_buy'
        elif not pass_wr_buy:
            block = 'wr_buy'
        elif not pass_4h_buy:
            block = '4h_buy'
        elif not pass_sr_buy:
            block = 'sr_buy'
        elif not pass_drift:
            block = 'drift_buy'
        elif is_strong_uptrend and rsi_sweet and has_macd_momentum:
            action = 'STRONG_BUY'
        else:
            action = 'BUY'
    elif has_trend_strength and is_downtrend and macd_bearish_cross and rsi_safe_sell:
        if not pass_wick_sell:
            block = 'wick_sell'
        elif not pass_macd_strength_sell:
            block = 'weak_macd_sell'
        elif not pass_ema20_chase_sell:
            block = 'chase_sell'
        elif not pass_kdj_sell:
            block = 'kdj_sell'
        elif not pass_wr_sell:
            block = 'wr_sell'
        elif not pass_4h_sell:
            block = '4h_sell'
        elif not pass_sr_sell:
            block = 'sr_sell'
        elif not pass_drift:
            block = 'drift_sell'
        elif is_strong_downtrend and rsi_sweet and has_macd_momentum:
            action = 'STRONG_SELL'
        else:
            action = 'SELL'
    else:
        block = 'conditions'

    return {
        'action': action, 'block': block,
        'news_reason': news_reason, 'sr_buy_warn': sr_buy_warn, 'sr_sell_warn': sr_sell_warn,
        'htf_buy_warn': htf_buy_warn, 'htf_sell_warn': htf_sell_warn,
        'drift_warn': drift_warn, 'upper_wick_ratio': upper_wick_ratio, 'lower_wick_ratio': lower_wick_ratio,
        'c_close': c_close, 'price': price, 'bar_time': df.index[ci],
        'ema_20': ema_20, 'ema_50': ema_50, 'ema_200': ema_200, 'has_ema200': has_ema200,
        'macd': macd, 'macd_sig': macd_sig, 'macd_hist': macd_hist,
        'rsi': rsi, 'rsi_4h': rsi_4h, 'macd_hist_4h': macd_hist_4h, 'macd_hist_diff_4h': macd_hist_diff_4h, 'body_4h': body_4h,
        'kdj_k': kdj_k, 'kdj_d': kdj_d, 'kdj_j': kdj_j, 'wr_14': wr_14,
        'atr': atr, 'adx': adx, 'adx_threshold': adx_th,
        'slope_norm': slope_norm,
        'has_trend_strength': has_trend_strength,
        'macd_bullish_cross': macd_bullish_cross, 'macd_bearish_cross': macd_bearish_cross,
        'ema_aligned_bull': ema_aligned_bull, 'ema_aligned_bear': ema_aligned_bear,
        'is_uptrend': is_uptrend, 'is_downtrend': is_downtrend,
        'is_strong_uptrend': is_strong_uptrend, 'is_strong_downtrend': is_strong_downtrend,
        'rsi_safe_buy': rsi_safe_buy, 'rsi_safe_sell': rsi_safe_sell,
    }


# =============================================================================
# Risk management
# =============================================================================
def get_risk_reward(pair_info: dict) -> float:
    return float(pair_info.get('risk_reward', DEFAULT_RISK_REWARD))


def get_sl_tp_distance(pair_info: dict, atr: float) -> tuple:
    sl_distance = max(atr * pair_info.get('sl_multiplier', 1.5), pair_info.get('min_pips', 15) * pair_info['pip_value'])
    return sl_distance, sl_distance * get_risk_reward(pair_info)


def get_spread(pair_info: dict, price: float) -> float:
    """Estimated round-trip trading cost in price units."""
    if 'spread_pct' in pair_info:
        return price * float(pair_info['spread_pct'])
    return float(pair_info.get('spread', 0.0))


def format_distance(pair_info: dict, distance: float) -> str:
    """Human readable SL/TP distance in the instrument's natural unit."""
    asset_type = pair_info.get('asset_type', 'forex')
    if asset_type == 'forex':
        return f"{distance / pair_info['pip_value']:.1f} pips"
    decimals = pair_info.get('decimals', 2)
    unit = 'USDT' if asset_type == 'crypto' else pair_info.get('quote_currency', 'USD')
    return f"{distance:,.{decimals}f} {unit}"


def calculate_position_size(pair_info: dict, price: float, sl_distance: float, account_balance: float,
                            risk_pct: float, jpy_rate: float, max_margin_ratio: float = 0.70) -> dict:
    """
    Size the position so the loss at SL ~= risk_pct% of the balance, respecting the broker's
    minimum unit / step and a margin cap. Returns the ACTUAL loss/profit for the rounded size.
    """
    asset_type = pair_info.get('asset_type', 'forex')
    leverage = pair_info.get('leverage', 25.0)
    rr = get_risk_reward(pair_info)
    if asset_type == 'forex':
        step, min_units = 1000.0, 1000.0  # 国内FXのミニロット 1,000通貨単位
    else:
        step = float(pair_info.get('unit_step', 0.001 if asset_type == 'crypto' else 0.1))
        min_units = float(pair_info.get('min_units', step))

    target_loss = round(account_balance * (risk_pct / 100.0), 0)
    loss_per_unit = sl_distance * jpy_rate

    def floor_step(x):
        return math.floor(x / step + 1e-9) * step

    units = floor_step(target_loss / loss_per_unit) if loss_per_unit > 0 else min_units
    min_lot_forced = units < min_units
    if min_lot_forced:
        units = min_units

    margin = units * price * jpy_rate / leverage
    max_margin = account_balance * max_margin_ratio
    margin_capped = False
    if margin > max_margin and margin > 0:
        units = max(min_units, floor_step(units * max_margin / margin))
        margin_capped = True
        margin = units * price * jpy_rate / leverage

    units = int(round(units)) if asset_type == 'forex' else round(units, 6)
    actual_loss = units * sl_distance * jpy_rate
    warnings = []
    if min_lot_forced and actual_loss > target_loss * 1.05:
        warnings.append(f"最小取引単位でも想定損失(¥{actual_loss:,.0f})が許容損失(¥{target_loss:,.0f})を超えます。見送りまたは資金増額を検討してください")
    if margin_capped:
        warnings.append(f"証拠金上限（残高の{int(max_margin_ratio * 100)}%）により数量を抑制しています")
    if margin > account_balance:
        warnings.append("必要証拠金が口座残高を超えています（発注不可）")

    return {
        'units': units,
        'margin_jpy': round(margin, 0),
        'target_loss_jpy': target_loss,
        'loss_jpy': round(actual_loss, 0),
        'profit_jpy': round(actual_loss * rr, 0),
        'warnings': warnings,
    }


def _bar_time_jst(ts) -> str:
    if isinstance(ts, pd.Timestamp):
        if ts.tzinfo is not None:
            ts = ts.tz_convert(JST)
        return ts.strftime('%Y-%m-%d %H:%M')
    return str(ts)


# =============================================================================
# Live signal
# =============================================================================
def analyze_low_risk_signal(df: pd.DataFrame, pair_symbol: str, account_balance: float = 100000.0, risk_pct: float = 1.5,
                            df_4h: pd.DataFrame = None, timeframe: str = '1h', now=None) -> dict:
    """
    Evaluate Low-Risk Trading Condition on the latest CLOSED bar (see evaluate_signal_conditions)
    and build the trade plan (SL/TP, lot size with live JPY rate, margin).
    `df` should contain at least ~250 bars (use get_signal_data()) so EMA200 is valid.
    """
    if len(df) < 50:
        return {'status': 'INSUFFICIENT_DATA'}

    pair_info = SUPPORTED_PAIRS[pair_symbol]
    if 'ema_20' not in df.columns:
        df = compute_indicators(df)
    if df_4h is None and 'rsi_4h' not in df.columns:
        df = add_htf_rsi(df, timeframe)

    ci = get_closed_bar_index(df, timeframe, now=now, data_delay_min=pair_info.get('data_delay_min', 0))
    price = float(df['Close'].iloc[-1])   # current market price for order pricing

    # Legacy: explicit 4H dataframe provided
    rsi_4h = None
    if df_4h is not None and len(df_4h) >= 20:
        if 'rsi' not in df_4h.columns:
            df_4h = compute_indicators(df_4h)
        ci_4h = get_closed_bar_index(df_4h, '4h', now=now)
        rsi_4h = _f(df_4h['rsi'].iloc[ci_4h])

    decision_time = now if now is not None else pd.Timestamp.now(tz='UTC')
    c = evaluate_signal_conditions(df, ci, pair_symbol, decision_time=decision_time, live_price=price, rsi_4h=rsi_4h)
    action, rsi, adx, adx_th, rsi_4h = c['action'], c['rsi'], c['adx'], c['adx_threshold'], c['rsi_4h']

    reasons = []
    if c['block'] == 'news':
        action_jp, confidence = '様子見（重要指標警戒）', 20
        reasons.append(c['news_reason'])
    elif c['block'] == 'wick_buy':
        action_jp, confidence = '様子見（上ヒゲ警戒）', 40
        reasons.append(f"【上ヒゲ反落警戒】確定足の上ヒゲ比率({c['upper_wick_ratio'] * 100:.0f}% > 60%)が高く、高値圏での強い売り圧力が確認されたため買い見送り")
    elif c['block'] == 'wick_sell':
        action_jp, confidence = '様子見（下ヒゲ警戒）', 40
        reasons.append(f"【下ヒゲ反発警戒】確定足の下ヒゲ比率({c['lower_wick_ratio'] * 100:.0f}% > 60%)が高く、安値圏での強い買い支えが確認されたため売り見送り")
    elif c['block'] in ('weak_macd_buy', 'weak_macd_sell'):
        action_jp, confidence = '様子見（微細クロス警戒）', 42
        reasons.append("【MACD微細クロス警戒】MACDとシグナルの乖離幅が極小（ノイズ圏）で推進力が不足しているため見送り")
    elif c['block'] == 'chase_buy':
        action_jp, confidence = '様子見（高値追い警戒）', 45
        reasons.append("【EMA20乖離・高値掴み警戒】確定足がEMA20から+1.0ATRを超えて上放れた陽線のため、ジャンピングキャッチを避けて買い見送り")
    elif c['block'] == 'chase_sell':
        action_jp, confidence = '様子見（突っ込み売り警戒）', 45
        reasons.append("【EMA20乖離・突っ込み売り警戒】確定足がEMA20から-1.0ATRを超えて下放れた陰線のため、底値での突っ込み売りを避けて売り見送り")
    elif c['block'] == 'kdj_buy':
        action_jp, confidence = '様子見（KDJ方向不一致）', 45
        reasons.append(f"【KDJモメンタム警戒】KDJのK値({c['kdj_k']:.1f})がD値({c['kdj_d']:.1f})を下回っており、短期の押し目反発が未完了のため買い見送り")
    elif c['block'] == 'kdj_sell':
        action_jp, confidence = '様子見（KDJ方向不一致）', 45
        reasons.append(f"【KDJモメンタム警戒】KDJのK値({c['kdj_k']:.1f})がD値({c['kdj_d']:.1f})を上回っており、短期の戻り反落が未完了のため売り見送り")
    elif c['block'] == 'wr_buy':
        action_jp, confidence = '様子見（WR推進力不足）', 45
        reasons.append(f"【Williams %R警戒】WR14({c['wr_14']:.1f}% < -60%)が直近レンジ下位圏に留まり、上昇推進力が不足しているため買い見送り")
    elif c['block'] == 'wr_sell':
        action_jp, confidence = '様子見（WR推進力不足）', 45
        reasons.append(f"【Williams %R警戒】WR14({c['wr_14']:.1f}% > -40%)が直近レンジ上位圏に留まり、下落推進力が不足しているため売り見送り")
    elif c['block'] == '4h_buy':
        action_jp, confidence = '様子見（上位足警戒）', 45
        reasons.append(c.get('htf_buy_warn') or f"【上位足過熱警戒】4時間足RSI({rsi_4h:.1f} >= 64)が買われすぎ水準のため、天井掴み・反落リスクを警戒し買い見送り")
    elif c['block'] == 'sr_buy':
        action_jp, confidence = '様子見（レジスタンス警戒）', 45
        reasons.append(c['sr_buy_warn'])
    elif c['block'] == 'drift_buy':
        action_jp, confidence = '様子見（初動乖離警戒）', 45
        reasons.append(c['drift_warn'])
    elif c['block'] == '4h_sell':
        action_jp, confidence = '様子見（上位足警戒）', 45
        reasons.append(c.get('htf_sell_warn') or f"【上位足底値警戒】4時間足RSI({rsi_4h:.1f} <= 36)が底値反発水準のため、急反発・上昇転化リスクを警戒し売り見送り")
    elif c['block'] == 'sr_sell':
        action_jp, confidence = '様子見（サポート警戒）', 45
        reasons.append(c['sr_sell_warn'])
    elif c['block'] == 'drift_sell':
        action_jp, confidence = '様子見（初動乖離警戒）', 45
        reasons.append(c['drift_warn'])
    elif action == 'STRONG_BUY':
        action_jp, confidence = '低リスク【買い】', 88
        reasons.append("【確定足】MACDゴールデンクロス発生（シグナル明確上抜け・初動検知）")
        reasons.append(f"ADX({adx:.1f} >= {adx_th:.0f})が上昇トレンドの強い勢いを確認")
        reasons.append("EMA200・EMA50ともに上回り、短中期EMA(20>=50)も上昇順張り一致")
        reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の押し目反発エリア")
        if rsi_4h is not None:
            reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も過熱感なく上昇余地あり")
    elif action == 'BUY':
        action_jp, confidence = '押し目【買い検討】', 75
        reasons.append("【確定足】MACDゴールデンクロス確認済み（波の初動エントリー）")
        reasons.append(f"ADX({adx:.1f} >= {adx_th:.0f})がレンジを脱しトレンド発生を確認")
        reasons.append("EMA20がEMA50の上を推移（短中期の順張り方向が一致）")
        reasons.append(f"RSI({rsi:.1f})が過熱感なく健全な水準")
        if rsi_4h is not None:
            reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も過熱感なし")
    elif action == 'STRONG_SELL':
        action_jp, confidence = '低リスク【売り】', 88
        reasons.append("【確定足】MACDデッドクロス発生（シグナル明確下抜け・初動検知）")
        reasons.append(f"ADX({adx:.1f} >= {adx_th:.0f})が下降トレンドの強い勢いを確認")
        reasons.append("EMA200・EMA50ともに下回り、短中期EMA(20<=50)も下降順張り一致")
        reasons.append(f"RSI({rsi:.1f})が42〜58の絶好の戻り売りエリア")
        if rsi_4h is not None:
            reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も安値警戒なく適正水準")
    elif action == 'SELL':
        action_jp, confidence = '戻り目【売り検討】', 75
        reasons.append("【確定足】MACDデッドクロス確認済み（波の初動エントリー）")
        reasons.append(f"ADX({adx:.1f} >= {adx_th:.0f})がレンジを脱しトレンド発生を確認")
        reasons.append("EMA20がEMA50の下を推移（短中期の順張り方向が一致）")
        reasons.append(f"RSI({rsi:.1f})が安値警戒なく健全な水準")
        if rsi_4h is not None:
            reasons.append(f"上位足(4H)RSI({rsi_4h:.1f})も安値警戒なし")
    else:
        # NEUTRAL (WAIT) - Explain exactly why
        action_jp, confidence = '様子見（Wait）', 35
        if not c['has_ema200']:
            reasons.append("EMA200の算出に必要な過去データが不足しているため、トレンド判定を保留しています")
        elif not c['has_trend_strength']:
            reasons.append(f"ADX({adx:.1f} < {adx_th:.0f})低調：方向感のないもみ合いレンジ相場（ダマシ回避のため見送り推奨）")
        elif not (c['macd_bullish_cross'] or c['macd_bearish_cross']):
            reasons.append("MACDに明確なクロス初動（ゴールデン/デッドクロス）が発生していません（待機推奨）")
        elif c['is_uptrend'] and not c['rsi_safe_buy']:
            reasons.append(f"RSI({rsi:.1f})が高値警戒水準（高値掴みを避けるため見送り）" if rsi > 62 else f"RSI({rsi:.1f})の押し目形成待ち")
        elif c['is_downtrend'] and not c['rsi_safe_sell']:
            reasons.append(f"RSI({rsi:.1f})が安値警戒水準（底値売りを避けるため見送り）" if rsi < 38 else f"RSI({rsi:.1f})の戻り目形成待ち")
        elif not c['is_uptrend'] and not c['is_downtrend']:
            if not c['ema_aligned_bull'] and not c['ema_aligned_bear']:
                reasons.append("短中期EMA(20/50)の序列が不一致（ダマシ回避のため見送り推奨）")
            else:
                reasons.append("EMA50の傾きが水平または逆行しておりトレンド不十分")
        else:
            reasons.append("低リスク条件が全て揃っていないため待機を推奨")

    tf_label = {'15m': '15分足', '1h': '1時間足', '4h': '4時間足', '1d': '日足'}.get(timeframe, timeframe)
    reasons.append(f"※{tf_label}（確定足）基準で判定中（次の足確定までシグナル固定・ブレ防止）")

    # --- Risk Management ---
    rr_mult = get_risk_reward(pair_info)
    sl_distance, tp_distance = get_sl_tp_distance(pair_info, c['atr'])
    quote_curr = pair_info.get('quote_currency', 'USD')
    asset_type = pair_info.get('asset_type', 'forex')
    leverage = pair_info.get('leverage', 25.0)
    decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
    jpy_rate = get_jpy_rate(quote_curr)

    if action in ('STRONG_SELL', 'SELL'):
        sl_price = round(price + sl_distance, decimals)
        tp_price = round(price - tp_distance, decimals)
    else:
        sl_price = round(price - sl_distance, decimals)
        tp_price = round(price + tp_distance, decimals)

    size = calculate_position_size(pair_info, price, sl_distance, account_balance, risk_pct, jpy_rate)
    units = size['units']
    unit_name = pair_info.get('unit_name', '通貨')
    if asset_type == 'forex':
        recommended_lots = round(units / 100000.0, 3)
        units_display = f"{units:,} 通貨"
        lots_display = f"{recommended_lots} Lot"
    else:
        recommended_lots = units
        units_display = f"{units} {unit_name}"
        lots_display = units_display

    if action != 'NEUTRAL':
        for w in size['warnings']:
            reasons.insert(len(reasons) - 1, f"【数量注意】{w}")

    if c['macd_bullish_cross']:
        macd_status = "GC発生(初動上抜け)"
    elif c['macd_bearish_cross']:
        macd_status = "DC発生(初動下抜け)"
    else:
        macd_status = "中立(クロス待ち)"

    pip_val = pair_info['pip_value']
    required_margin = size['margin_jpy']
    return {
        'symbol': pair_symbol,
        'name': pair_info['name'],
        'asset_type': asset_type,
        'current_price': price,
        'bar_time': _bar_time_jst(c['bar_time']),
        'action': action,
        'action_jp': action_jp,
        'confidence': confidence,
        'reasons': reasons,
        'indicators': {
            'rsi': round(rsi, 2),
            'rsi_4h': round(rsi_4h, 1) if rsi_4h is not None else None,
            'adx': round(adx, 1),
            'macd_line': round(c['macd'], 6),
            'macd_signal': round(c['macd_sig'], 6),
            'macd_hist': round(c['macd_hist'], 6),
            'macd_status': macd_status,
            'ema_20': round(c['ema_20'], decimals),
            'ema_50': round(c['ema_50'], decimals),
            'ema_200': round(c['ema_200'], decimals) if c['has_ema200'] else None,
            'atr': round(c['atr'], 6),
            'kdj_k': round(c['kdj_k'], 1) if c.get('kdj_k') is not None else None,
            'kdj_d': round(c['kdj_d'], 1) if c.get('kdj_d') is not None else None,
            'kdj_j': round(c['kdj_j'], 1) if c.get('kdj_j') is not None else None,
            'wr_14': round(c['wr_14'], 1) if c.get('wr_14') is not None else None,
        },
        'trade_plan': {
            'entry_price': price,
            'stop_loss': sl_price,
            'take_profit': tp_price,
            'sl_pips': round(sl_distance / pip_val, 1),
            'tp_pips': round(tp_distance / pip_val, 1),
            'sl_distance': round(sl_distance, decimals),
            'tp_distance': round(tp_distance, decimals),
            'sl_distance_display': format_distance(pair_info, sl_distance),
            'tp_distance_display': format_distance(pair_info, tp_distance),
            'risk_reward_ratio': f'1 : {rr_mult}',
            'recommended_units': units,
            'recommended_lots': recommended_lots,
            'units_display': units_display,
            'lots_display': lots_display,
            'unit_name': unit_name,
            'asset_type': asset_type,
            'leverage': leverage,
            'jpy_rate': round(jpy_rate, 3),
            'target_loss_jpy': size['target_loss_jpy'],
            'estimated_loss_jpy': size['loss_jpy'],
            'estimated_profit_jpy': size['profit_jpy'],
            'risk_warnings': size['warnings'],
            'required_margin_jpy': required_margin,
            'margin_usage_pct': round((required_margin / account_balance) * 100, 1) if account_balance > 0 else 0.0,
            'effective_leverage': round((required_margin * leverage) / account_balance, 1) if account_balance > 0 else 0.0
        }
    }


# =============================================================================
# Backtest
# =============================================================================
def run_backtest(pair_symbol: str, timeframe: str = '1h', initial_balance: float = 100000.0, risk_pct: float = 1.5,
                 lookback: int = 400, adx_threshold: float = None, include_costs: bool = True) -> dict:
    """
    Run backtest on historical data with EXACTLY the same rules as the live signal
    (evaluate_signal_conditions). Entry at the signal bar's close, exits on later bars' High/Low.
    When both SL and TP are touched within one bar, SL is assumed first (conservative).
    Trading costs: the estimated spread is paid half on entry and half on exit.
    Note: JPY conversion uses the current rate for the whole period.
    Optimized with pre-extracted NumPy arrays and vectorized indicators for >10x speedup.
    """
    pair_info = SUPPORTED_PAIRS[pair_symbol]
    df = fetch_pair_data(pair_symbol, timeframe=timeframe, limit=lookback + WARMUP_BARS)
    df = compute_indicators(df)
    df = add_htf_rsi(df, timeframe)

    quote_curr = pair_info.get('quote_currency', 'USD')
    decimals = pair_info.get('decimals', 3 if quote_curr == 'JPY' else 5)
    pip_val = pair_info['pip_value']
    jpy_rate = get_jpy_rate(quote_curr)
    delta = TIMEFRAME_DELTA.get(timeframe, pd.Timedelta(hours=1))

    last_closed = get_closed_bar_index(df, timeframe, data_delay_min=pair_info.get('data_delay_min', 0))
    start = max(60, last_closed + 1 - lookback)

    balance = initial_balance
    equity_curve = []
    trades = []
    total_cost = 0.0
    active = None

    # NumPy arrays extraction for O(1) high-speed scalar access
    open_arr = df['Open'].to_numpy(dtype=float)
    c_close_arr = df['Close'].to_numpy(dtype=float)
    high_arr = df['High'].to_numpy(dtype=float)
    low_arr = df['Low'].to_numpy(dtype=float)
    ema_20_arr = df['ema_20'].to_numpy(dtype=float)
    ema_50_arr = df['ema_50'].to_numpy(dtype=float)
    ema_200_arr = df['ema_200'].to_numpy(dtype=float)
    macd_arr = df['macd_line'].to_numpy(dtype=float)
    macd_sig_arr = df['macd_signal'].to_numpy(dtype=float)
    macd_hist_arr = df['macd_hist'].to_numpy(dtype=float)
    rsi_arr = df['rsi'].to_numpy(dtype=float)
    atr_arr = df['atr'].to_numpy(dtype=float)
    adx_arr = df['adx'].to_numpy(dtype=float)
    slope_arr = df['ema_50_slope'].to_numpy(dtype=float)
    rsi_4h_arr = df['rsi_4h'].to_numpy(dtype=float) if 'rsi_4h' in df.columns else np.full(len(df), np.nan)
    macd_hist_4h_arr = df['macd_hist_4h'].to_numpy(dtype=float) if 'macd_hist_4h' in df.columns else np.full(len(df), np.nan)
    macd_hist_diff_4h_arr = df['macd_hist_diff_4h'].to_numpy(dtype=float) if 'macd_hist_diff_4h' in df.columns else np.full(len(df), np.nan)
    body_4h_arr = df['body_4h'].to_numpy(dtype=float) if 'body_4h' in df.columns else np.full(len(df), np.nan)
    kdj_k_arr = df['kdj_k'].to_numpy(dtype=float) if 'kdj_k' in df.columns else np.full(len(df), np.nan)
    kdj_d_arr = df['kdj_d'].to_numpy(dtype=float) if 'kdj_d' in df.columns else np.full(len(df), np.nan)
    wr_14_arr = df['wr_14'].to_numpy(dtype=float) if 'wr_14' in df.columns else np.full(len(df), np.nan)

    # Rolling min/max for support/resistance (window 14 strictly before closed bar ci)
    recent_low_arr = df['Low'].shift(1).rolling(14, min_periods=1).min().to_numpy(dtype=float)
    recent_high_arr = df['High'].shift(1).rolling(14, min_periods=1).max().to_numpy(dtype=float)

    # Pre-extract timestamps & settings
    timestamps = df.index
    asset_type = pair_info.get('asset_type', 'forex')
    target_adx = adx_threshold if adx_threshold is not None else pair_info.get('adx_threshold', 20.0)
    if asset_type == 'crypto' and adx_threshold is None:
        target_adx = max(target_adx, 23.0)

    # Pre-check economic news guard for each bar's decision time with cached calendar
    calendar = _load_calendar()
    news_risk_arr = np.array([
        check_economic_news_guard(ts + delta, pair_symbol, asset_type, calendar=calendar)[0]
        for ts in timestamps[start:last_closed + 1]
    ], dtype=bool)

    # Pre-format bar times for equity curve & trades
    bar_times = [_bar_time_jst(ts) for ts in timestamps[start:last_closed + 1]]

    breakout_margin_factor = 0.25
    buffer_factor = 0.75
    min_sr_dist = 15.0 * pip_val

    for idx, i in enumerate(range(start, last_closed + 1)):
        close = c_close_arr[i]
        high = high_arr[i]
        low = low_arr[i]
        bar_time = bar_times[idx]

        # Check open position exit
        if active is not None:
            exit_level, exit_reason = None, None
            if active['type'] == 'BUY':
                if low <= active['sl']:
                    exit_level, exit_reason = active['sl'], 'STOP_LOSS (損切り)'
                elif high >= active['tp']:
                    exit_level, exit_reason = active['tp'], 'TAKE_PROFIT (利確)'
            else:
                if high >= active['sl']:
                    exit_level, exit_reason = active['sl'], 'STOP_LOSS (損切り)'
                elif low <= active['tp']:
                    exit_level, exit_reason = active['tp'], 'TAKE_PROFIT (利確)'

            if exit_level is not None:
                half = active['half_spread']
                if active['type'] == 'BUY':
                    exit_fill = exit_level - half
                    diff = exit_fill - active['fill_price']
                else:
                    exit_fill = exit_level + half
                    diff = active['fill_price'] - exit_fill
                pnl_jpy = diff * active['units'] * jpy_rate
                balance += pnl_jpy
                total_cost += active['cost_jpy']
                active.update({
                    'exit_time': bar_time,
                    'exit_price': round(exit_level, decimals),
                    'pnl_jpy': round(pnl_jpy, 1),
                    'exit_reason': exit_reason,
                    'return_pct': round((pnl_jpy / active['margin']) * 100, 2) if active['margin'] > 0 else 0.0,
                })
                for k in ('half_spread', 'fill_price'):
                    active.pop(k, None)
                trades.append(active)
                active = None

        equity_curve.append({'time': bar_time, 'balance': round(balance, 1)})

        if active is None:
            if news_risk_arr[idx]:
                continue

            adx = adx_arr[i]
            if math.isnan(adx) or adx < target_adx:
                continue

            c_close = close
            price = close
            atr = atr_arr[i] if not math.isnan(atr_arr[i]) else (price * 0.005)
            ema_20 = ema_20_arr[i] if not math.isnan(ema_20_arr[i]) else c_close
            ema_50 = ema_50_arr[i] if not math.isnan(ema_50_arr[i]) else c_close
            ema_200 = ema_200_arr[i]
            has_ema200 = not math.isnan(ema_200)

            if not has_ema200:
                continue

            slope_norm = (slope_arr[i] / atr) if atr > 0 and not math.isnan(slope_arr[i]) else 0.0
            ema_aligned_bull = (ema_20 >= ema_50)
            ema_aligned_bear = (ema_20 <= ema_50)

            # Trend alignment
            is_strong_uptrend = (c_close > ema_50) and (ema_50 > ema_200) and (c_close > ema_200) and (slope_norm > 0) and ema_aligned_bull
            is_uptrend = (c_close > ema_200 or (c_close > ema_50 and ema_50 >= ema_200)) and (slope_norm >= -SLOPE_TOLERANCE_ATR) and ema_aligned_bull

            is_strong_downtrend = (c_close < ema_50) and (ema_50 < ema_200) and (c_close < ema_200) and (slope_norm < 0) and ema_aligned_bear
            is_downtrend = (c_close < ema_200 or (c_close < ema_50 and ema_50 <= ema_200)) and (slope_norm <= SLOPE_TOLERANCE_ATR) and ema_aligned_bear

            if not is_uptrend and not is_downtrend:
                continue

            # MACD cross + ③ Delayed cross reversal guard
            c_open = open_arr[i]
            macd = macd_arr[i] if not math.isnan(macd_arr[i]) else 0.0
            macd_sig = macd_sig_arr[i] if not math.isnan(macd_sig_arr[i]) else 0.0
            macd_hist = macd_hist_arr[i] if not math.isnan(macd_hist_arr[i]) else 0.0
            prev_macd = macd_arr[i - 1] if not math.isnan(macd_arr[i - 1]) else 0.0
            prev_sig = macd_sig_arr[i - 1] if not math.isnan(macd_sig_arr[i - 1]) else 0.0
            prev_hist = macd_hist_arr[i - 1] if not math.isnan(macd_hist_arr[i - 1]) else 0.0
            prev2_macd = macd_arr[i - 2] if not math.isnan(macd_arr[i - 2]) else 0.0
            prev2_sig = macd_sig_arr[i - 2] if not math.isnan(macd_sig_arr[i - 2]) else 0.0

            gc_now = (prev_macd <= prev_sig) and (macd > macd_sig)
            gc_prev = (prev2_macd <= prev2_sig) and (prev_macd > prev_sig) and (macd > macd_sig)
            dc_now = (prev_macd >= prev_sig) and (macd < macd_sig)
            dc_prev = (prev2_macd >= prev2_sig) and (prev_macd < prev_sig) and (macd < macd_sig)

            if gc_prev:
                if c_close < ema_20 or macd_hist < prev_hist * 0.30:
                    gc_prev = False
            if dc_prev:
                if c_close > ema_20 or abs(macd_hist) < abs(prev_hist) * 0.30:
                    dc_prev = False

            if asset_type == 'crypto':
                prev_atr = atr_arr[i - 1] if not math.isnan(atr_arr[i - 1]) else atr
                if not (atr > prev_atr and adx >= 25.0):
                    gc_now = False
                    dc_now = False

            macd_bullish_cross = gc_now or gc_prev
            macd_bearish_cross = dc_now or dc_prev

            # ① Minimum MACD cross strength (reject micro-cross noise)
            if abs(macd_hist) < atr * MIN_MACD_PULLBACK_ATR:
                continue
            is_pullback_buy = (c_close < c_open - 0.20 * atr) and (c_close >= ema_20)
            is_pullback_sell = (c_close > c_open + 0.20 * atr) and (c_close <= ema_20)

            rsi = rsi_arr[i] if not math.isnan(rsi_arr[i]) else 50.0
            rsi_4h = rsi_4h_arr[i]
            rsi_sweet = 42.0 <= rsi <= 58.0
            has_macd_momentum = abs(macd_hist) >= atr * MACD_MOMENTUM_ATR

            # Support / Resistance & Candle Wick check
            buffer = max(atr * buffer_factor, min_sr_dist)
            breakout_margin = atr * breakout_margin_factor
            r_low = recent_low_arr[i]
            r_high = recent_high_arr[i]

            bar_range = high - low
            if bar_range > 0:
                upper_wick_ratio = (high - max(c_open, c_close)) / bar_range
                lower_wick_ratio = (min(c_open, c_close) - low) / bar_range
            else:
                upper_wick_ratio = lower_wick_ratio = 0.0

            action = 'NEUTRAL'

            if is_uptrend and macd_bullish_cross and (40.0 <= rsi <= 62.0) and (upper_wick_ratio <= MAX_OPPOSING_WICK_RATIO):
                pass_macd_buy = is_pullback_buy or (abs(macd_hist) >= atr * MIN_MACD_CROSS_ATR)
                pass_chase_buy = not ((c_close - ema_20) > atr * MAX_EMA20_CHASE_ATR and c_close > c_open)
                pass_osc_buy = True
                if asset_type == 'forex' and not (math.isnan(kdj_k_arr[i]) or math.isnan(kdj_d_arr[i])):
                    pass_osc_buy = kdj_k_arr[i] >= kdj_d_arr[i]
                elif asset_type == 'crypto' and not math.isnan(wr_14_arr[i]):
                    pass_osc_buy = wr_14_arr[i] >= -60.0
                pass_4h_buy = True
                if not math.isnan(rsi_4h) and rsi_4h >= 64.0:
                    pass_4h_buy = False
                elif asset_type == 'crypto' and not math.isnan(macd_hist_4h_arr[i]) and macd_hist_4h_arr[i] <= 0:
                    pass_4h_buy = False
                elif not math.isnan(macd_hist_4h_arr[i]) and not math.isnan(macd_hist_diff_4h_arr[i]) and not math.isnan(body_4h_arr[i]):
                    mh4 = macd_hist_4h_arr[i]
                    mhd4 = macd_hist_diff_4h_arr[i]
                    b4 = body_4h_arr[i]
                    if mh4 < 0 and (b4 < 0 or mhd4 < 0):
                        pass_4h_buy = False
                    elif b4 < -0.10 * atr and mhd4 < 0:
                        pass_4h_buy = False
                pass_sr_buy = not ((r_high - buffer) <= c_close <= (r_high + breakout_margin)) if i >= 16 else True

                if pass_macd_buy and pass_chase_buy and pass_osc_buy and pass_4h_buy and pass_sr_buy:
                    if is_strong_uptrend and rsi_sweet and has_macd_momentum:
                        action = 'STRONG_BUY'
                    else:
                        action = 'BUY'

            elif is_downtrend and macd_bearish_cross and (38.0 <= rsi <= 60.0) and (lower_wick_ratio <= MAX_OPPOSING_WICK_RATIO):
                pass_macd_sell = is_pullback_sell or (abs(macd_hist) >= atr * MIN_MACD_CROSS_ATR)
                pass_chase_sell = not ((ema_20 - c_close) > atr * MAX_EMA20_CHASE_ATR and c_close < c_open)
                pass_osc_sell = True
                if asset_type == 'forex' and not (math.isnan(kdj_k_arr[i]) or math.isnan(kdj_d_arr[i])):
                    pass_osc_sell = kdj_k_arr[i] <= kdj_d_arr[i]
                elif asset_type == 'crypto' and not math.isnan(wr_14_arr[i]):
                    pass_osc_sell = wr_14_arr[i] <= -40.0
                pass_4h_sell = True
                if not math.isnan(rsi_4h) and rsi_4h <= 36.0:
                    pass_4h_sell = False
                elif asset_type == 'crypto' and not math.isnan(macd_hist_4h_arr[i]) and macd_hist_4h_arr[i] >= 0:
                    pass_4h_sell = False
                elif not math.isnan(macd_hist_4h_arr[i]) and not math.isnan(macd_hist_diff_4h_arr[i]) and not math.isnan(body_4h_arr[i]):
                    mh4 = macd_hist_4h_arr[i]
                    mhd4 = macd_hist_diff_4h_arr[i]
                    b4 = body_4h_arr[i]
                    if mh4 > 0 and (b4 > 0 or mhd4 > 0):
                        pass_4h_sell = False
                    elif b4 > 0.10 * atr and mhd4 > 0:
                        pass_4h_sell = False
                pass_sr_sell = not ((r_low - breakout_margin) <= c_close <= (r_low + buffer)) if i >= 16 else True

                if pass_macd_sell and pass_chase_sell and pass_osc_sell and pass_4h_sell and pass_sr_sell:
                    if is_strong_downtrend and rsi_sweet and has_macd_momentum:
                        action = 'STRONG_SELL'
                    else:
                        action = 'SELL'

            if action == 'NEUTRAL':
                continue

            side = 'BUY' if 'BUY' in action else 'SELL'
            sl_dist, tp_dist = get_sl_tp_distance(pair_info, atr)
            size = calculate_position_size(pair_info, close, sl_dist, balance, risk_pct, jpy_rate)
            if size['margin_jpy'] > balance:
                continue
            spread = get_spread(pair_info, close) if include_costs else 0.0
            half = spread / 2.0
            active = {
                'symbol': pair_symbol,
                'type': side,
                'signal': action,
                'entry_time': bar_time,
                'entry_price': round(close, decimals),
                'fill_price': close + half if side == 'BUY' else close - half,
                'half_spread': half,
                'sl': round(close - sl_dist if side == 'BUY' else close + sl_dist, decimals),
                'tp': round(close + tp_dist if side == 'BUY' else close - tp_dist, decimals),
                'units': size['units'],
                'margin': round(size['margin_jpy'], 1),
                'cost_jpy': round(spread * size['units'] * jpy_rate, 1),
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
        peak = max(peak, b)
        if peak > 0:
            max_dd = max(max_dd, (peak - b) / peak * 100)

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
        'total_cost_jpy': round(total_cost, 1),
        'costs_included': include_costs,
        'jpy_rate_used': round(jpy_rate, 3),
        'max_drawdown_pct': round(max_dd, 1),
        'trades': trades[-20:],  # Last 20 trades for display
        'equity_curve': equity_curve[::max(1, len(equity_curve) // 50)]  # sample 50 points
    }


# =============================================================================
# Position Dynamic Exit Signals (Early TP & Early SL / Scenario Invalidation)
# =============================================================================
def evaluate_position_exit_signal(df: pd.DataFrame, symbol: str, side: str,
                                  entry_price: float, sl_price: float, tp_price: float,
                                  closed_idx: int = None, current_price: float = None,
                                  max_progress_pct: float = None) -> dict:
    """
    Evaluate whether an open position should consider an early take-profit or early stop-loss.
    Returns:
      {
        'signal': 'EARLY_TP' | 'EARLY_SL' | 'HOLD',
        'reason': str,
        'action_text': str,
        'progress_pct': float,
        'max_progress_pct': float,
        'price': float,
        'bar_time': str
      }
    """
    ci = (len(df) - 2) if closed_idx is None else closed_idx
    if ci < 2 or ci >= len(df):
        return {
            'signal': 'HOLD', 'reason': '', 'action_text': '',
            'progress_pct': 0.0, 'max_progress_pct': float(max_progress_pct or 0.0),
            'price': current_price or 0.0, 'bar_time': ''
        }

    row = df.iloc[ci]
    prev = df.iloc[ci - 1]
    close = float(row['Close'])
    price = float(current_price) if current_price is not None else close
    bar_time = _bar_time_jst(df.index[ci])

    pair_info = SUPPORTED_PAIRS.get(symbol, {})
    pip_val = pair_info.get('pip_value', 0.0001)
    decimals = pair_info.get('decimals', 5)

    atr = _f(row.get('atr'), price * 0.005)
    rsi = _f(row.get('rsi'), 50.0)
    prev_rsi = _f(prev.get('rsi'), 50.0)
    macd = _f(row.get('macd_line'), 0.0)
    macd_sig = _f(row.get('macd_signal'), 0.0)
    prev_macd = _f(prev.get('macd_line'), 0.0)
    prev_sig = _f(prev.get('macd_signal'), 0.0)
    ema_20 = _f(row.get('ema_20'), close)
    ema_50 = _f(row.get('ema_50'), close)
    ema_200 = _f(row.get('ema_200'))
    slope = _f(row.get('ema_50_slope'), 0.0)

    side_upper = (side or 'BUY').upper()
    is_buy = 'BUY' in side_upper

    # --- 1. Progress & peak favorable excursion calculation ---
    if is_buy:
        tp_dist = tp_price - entry_price
        sl_dist = entry_price - sl_price
        cur_profit = price - entry_price
        bar_best_profit = float(row.get('High', close)) - entry_price
    else:
        tp_dist = entry_price - tp_price
        sl_dist = sl_price - entry_price
        cur_profit = entry_price - price
        bar_best_profit = entry_price - float(row.get('Low', close))

    progress = (cur_profit / tp_dist) if tp_dist > 0 else 0.0
    progress_pct = round(progress * 100, 1)
    bar_peak_pct = round((bar_best_profit / tp_dist) * 100, 1) if tp_dist > 0 else 0.0
    peak_progress_pct = round(max(progress_pct, bar_peak_pct, float(max_progress_pct or 0.0)), 1)

    # --- 2. EARLY TAKE PROFIT (Early TP) ---
    # Triggered when profit is substantial (>= 50% to TP) and momentum is stalling
    if progress >= 0.50:
        early_tp_reason = None
        if is_buy:
            if prev_macd >= prev_sig and macd < macd_sig:
                early_tp_reason = "1時間足でMACDがデッドクロスし、上昇モメンタムの失速を検知しました。"
            elif prev_rsi >= 66.0 and rsi < prev_rsi - 1.5:
                early_tp_reason = f"RSIが買われすぎ水準({prev_rsi:.1f})から反落し、高値圏での失速を検知しました。"
            elif progress >= 0.85:
                early_tp_reason = f"目標利確価格(TP)の約{progress_pct:.0f}%に到達しました。手堅い利益確定ゾーンです。"
        else:
            if prev_macd <= prev_sig and macd > macd_sig:
                early_tp_reason = "1時間足でMACDがゴールデンクロスし、下落モメンタムの失速を検知しました。"
            elif prev_rsi <= 34.0 and rsi > prev_rsi + 1.5:
                early_tp_reason = f"RSIが売られすぎ水準({prev_rsi:.1f})から反発し、底値圏での失速を検知しました。"
            elif progress >= 0.85:
                early_tp_reason = f"目標利確価格(TP)の約{progress_pct:.0f}%に到達しました。手堅い利益確定ゾーンです。"

        if early_tp_reason:
            pips_gain = cur_profit / pip_val if pip_val > 0 else 0.0
            return {
                'signal': 'EARLY_TP',
                'reason': f"【目標進捗 {progress_pct:.0f}% (+{pips_gain:.1f}pips)】\n{early_tp_reason}\n反転による利益目減りを防ぐため、利確またはストップ引き上げを推奨します。",
                'action_text': "① 成行注文で【利益確定（利食い）】\n② または、逆指値(SL)を買値まで移動して【ノーリスク化（トレーリングストップ）】",
                'progress_pct': progress_pct,
                'max_progress_pct': peak_progress_pct,
                'price': round(price, decimals),
                'bar_time': bar_time
            }

    # --- 3. BREAKEVEN / PROFIT PROTECTION (Peak >= 50% -> Pullback to <= 15%) ---
    is_before_sl = (price > sl_price) if is_buy else (price < sl_price)
    if peak_progress_pct >= 50.0 and progress <= 0.15 and is_before_sl:
        lost_momentum = (close < ema_20 if is_buy else close > ema_20) or progress <= 0.0
        if lost_momentum:
            pips_now = cur_profit / pip_val if pip_val > 0 else 0.0
            sign_str = "+" if pips_now >= 0 else ""
            return {
                'signal': 'EARLY_SL',
                'reason': (
                    f"【利益保護・建値撤退警報（最大進捗 {peak_progress_pct:.0f}% ➜ 現在 {progress_pct:.0f}% / {sign_str}{pips_now:.1f}pips）】\n"
                    f"一時は目標利確(TP)の{peak_progress_pct:.0f}%まで順行しましたが、反転して建値付近まで押し戻されています。\n"
                    "勝ちトレードが負けに転落するのを防ぐため、早期撤退を推奨します。"
                ),
                'action_text': "当初の損切りライン(SL)まで耐えず、【建値決済または微益・微損での早期手仕舞い】を推奨します。",
                'progress_pct': progress_pct,
                'max_progress_pct': peak_progress_pct,
                'price': round(price, decimals),
                'bar_time': bar_time
            }

    # --- 4. EARLY STOP LOSS / SCENARIO INVALIDATION (Early SL) ---
    # Triggered before SL is hit when trend reverses against position (anywhere below Early TP zone)
    if progress < 0.50 and is_before_sl:
        early_sl_reason = None
        if is_buy:
            if ema_20 < ema_50 and close < ema_50:
                early_sl_reason = "1時間足でEMA20がEMA50を下抜け（デッドクロス）、下落トレンドへ転換しました。"
            elif ema_200 is not None and close < ema_200 and prev['Close'] >= ema_200:
                early_sl_reason = "大局の支持線であるEMA200を明確に下回り、買いシナリオが崩壊しました。"
            elif prev_macd >= prev_sig and macd < macd_sig and slope < -0.01 * atr:
                early_sl_reason = "強い下落モメンタムが発生し、EMA50の傾きが下向きに急傾斜しています。"
        else:
            if ema_20 > ema_50 and close > ema_50:
                early_sl_reason = "1時間足でEMA20がEMA50を上抜け（ゴールデンクロス）、上昇トレンドへ転換しました。"
            elif ema_200 is not None and close > ema_200 and prev['Close'] <= ema_200:
                early_sl_reason = "大局の抵抗線であるEMA200を明確に上回り、売りシナリオが崩壊しました。"
            elif prev_macd <= prev_sig and macd > macd_sig and slope > 0.01 * atr:
                early_sl_reason = "強い上昇モメンタムが発生し、EMA50の傾きが上向きに急傾斜しています。"

        if early_sl_reason:
            pips_diff = cur_profit / pip_val if pip_val > 0 else 0.0
            pips_label = f"+{pips_diff:.1f}pips" if pips_diff >= 0 else f"-{abs(pips_diff):.1f}pips"
            return {
                'signal': 'EARLY_SL',
                'reason': f"【シナリオ崩壊・逆転警戒 ({pips_label})】\n{early_sl_reason}\nエントリーの根拠が失われました。",
                'action_text': "当初の損切りライン(SL)に達する前ですが、損失拡大を防ぐため【早期手仕舞い（微損撤退）】を推奨します。",
                'progress_pct': progress_pct,
                'max_progress_pct': peak_progress_pct,
                'price': round(price, decimals),
                'bar_time': bar_time
            }

    return {
        'signal': 'HOLD',
        'reason': '',
        'action_text': '継続保有（シナリオ維持中）',
        'progress_pct': progress_pct,
        'max_progress_pct': peak_progress_pct,
        'price': round(price, decimals),
        'bar_time': bar_time
    }
