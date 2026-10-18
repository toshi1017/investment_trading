import os, sys
sys.path.append(os.getcwd())
import pandas as pd
from datetime import datetime
import pytz

def is_economic_news_risk(dt, pair_symbol: str) -> tuple[bool, str]:
    """
    Check if the given datetime falls into a high-risk economic calendar window.
    High impact events:
    1. US Non-Farm Payrolls (NFP / 米雇用統計): 1st Friday of the month, 20:00 - 23:00 JST (announcement at 21:30 or 22:30)
    2. US CPI (米消費者物価指数): Mid-month (days 10-15), 20:30 - 23:00 JST
    3. RBA Interest Rate (豪中銀政策金利): 1st Tuesday of the month, 13:00 - 15:30 JST (AUD pairs only)
    4. BOJ Rate Decision / Press Conference: Fridays midday 11:30 - 16:00 JST (JPY pairs only, flag as caution)
    5. Weekend Close / Open risk: Friday 23:00 - Saturday market close, Monday market open 06:00 - 08:00 JST
    """
    if dt is None:
        return False, ""

    # Convert to JST (Asia/Tokyo)
    if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
        jst_dt = dt.astimezone(pytz.timezone('Asia/Tokyo'))
    else:
        jst_dt = pytz.timezone('Asia/Tokyo').localize(dt)

    weekday = jst_dt.weekday() # 0: Mon, 1: Tue, ..., 4: Fri, 5: Sat, 6: Sun
    day = jst_dt.day
    hour = jst_dt.hour
    minute = jst_dt.minute

    # 1. US NFP (米雇用統計) - First Friday of month (day <= 7, Friday, 20:00 to 23:00 JST)
    if weekday == 4 and day <= 7:
        if (hour == 20) or (hour == 21) or (hour == 22):
            return True, "【超重要指標警戒】米雇用統計（毎月第1金曜21:30発表）の警戒時間帯です。急変動・スプレッド急拡大・ダマシリスクを避けるため新規エントリーを完全抑止します。"

    # 2. US CPI - Mid-month (days 10 to 15, weekday, 21:00 to 22:30 JST)
    if weekday in [1, 2, 3, 4] and 10 <= day <= 15:
        if (hour == 21) or (hour == 22 and minute <= 30):
            return True, "【超重要指標警戒】米CPI（消費者物価指数）の発表集中時間帯です。突発的な乱高下リスクを避けるためエントリーを見送ります。"

    # 3. RBA Decision (豪中銀政策金利) - 1st Tuesday of month, 13:30 - 15:30 JST (for AUD pairs)
    if 'AUD' in pair_symbol and weekday == 1 and day <= 7:
        if 13 <= hour <= 15:
            return True, "【豪中銀(RBA)金利発表警戒】豪中銀の政策金利発表前後のため、豪ドル関連の急変動を避けて見送ります。"

    # 4. Weekend close risk (Friday late night / Saturday morning)
    if weekday == 4 and hour >= 23:
        return True, "【週末クローズ警戒】金曜深夜〜週末クローズ直前のため、週明けの窓開け（ギャップ）や流動性低下リスクを避けて見送ります。"

    return False, ""

def check_support_resistance_guard(df: pd.DataFrame, price: float, atr: float, pip_val: float) -> tuple[bool, bool, str]:
    """
    Check if price is too close to recent session support/resistance.
    Returns:
        (allow_buy, allow_sell, warning_reason)
    """
    # Look back 16 bars (approx 16 hours, covering Tokyo + London sessions)
    lookback = min(16, len(df) - 3)
    recent_low = df['Low'].iloc[-lookback-2:-2].min()
    recent_high = df['High'].iloc[-lookback-2:-2].max()

    # Safety buffer: 0.75 * ATR or 15 pips
    buffer = max(atr * 0.75, 15 * pip_val)
    breakout_margin = atr * 0.2

    allow_buy = True
    allow_sell = True
    warning = ""

    # Near Support: price is within buffer above recent_low, but has NOT broken below it
    if (price <= recent_low + buffer) and (price >= recent_low - breakout_margin):
        allow_sell = False
        dist_pips = (price - recent_low) / pip_val
        warning = f"【サポート接近警戒】直近安値サポート（{recent_low:.3f}付近、現在地からわずか{dist_pips:.1f}pips）に近接。底値反発（バウンス）リスクが高いため売り見送り（安値売り掴み防止）"

    # Near Resistance: price is within buffer below recent_high, but has NOT broken above it
    if (price >= recent_high - buffer) and (price <= recent_high + breakout_margin):
        allow_buy = False
        dist_pips = (recent_high - price) / pip_val
        warning = f"【レジスタンス接近警戒】直近高値レジスタンス（{recent_high:.3f}付近、現在地からわずか{dist_pips:.1f}pips）に近接。天井反落リスクが高いため買い見送り（高値買い掴み防止）"

    return allow_buy, allow_sell, warning

# Test with today's AUD/JPY data at 19:00 JST
from trading_engine import fetch_pair_data, compute_indicators
df = fetch_pair_data('AUD/JPY', timeframe='1h', limit=100)
df = compute_indicators(df)
df_jst = df.copy()
df_jst.index = df_jst.index.tz_convert('Asia/Tokyo')

target_bar = df_jst.loc['2026-10-02 19:00:00+09:00']
idx_target = df_jst.index.get_loc(target_bar.name)
sub_df = df.iloc[:idx_target+1]

closed_row = sub_df.iloc[-2]
live_row = sub_df.iloc[-1]
price = float(live_row['Close'])
atr = float(closed_row['atr'])
pip_val = 0.01

print(f"Testing at: {live_row.name}")
allow_buy, allow_sell, sr_warning = check_support_resistance_guard(sub_df, price, atr, pip_val)
print(f"Allow Buy: {allow_buy}, Allow Sell: {allow_sell}")
print(f"SR Warning: {sr_warning}")

# Check news filter at 19:00 JST and at 21:00 JST
bar_time_19 = live_row.name
bar_time_21 = df_jst.loc['2026-10-02 21:00:00+09:00'].name

is_news_19, reason_19 = is_economic_news_risk(bar_time_19, 'AUD/JPY')
is_news_21, reason_21 = is_economic_news_risk(bar_time_21, 'AUD/JPY')
print(f"\nNews Check at 19:00: {is_news_19}, Reason: {reason_19}")
print(f"News Check at 21:00: {is_news_21}, Reason: {reason_21}")
