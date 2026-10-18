import os, sys
sys.path.append(os.getcwd())
import pandas as pd
import pytz
from datetime import datetime

def is_economic_news_risk(dt, pair_symbol: str) -> tuple[bool, str]:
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

    # Convert to JST (Asia/Tokyo)
    if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
        jst_dt = dt.astimezone(pytz.timezone('Asia/Tokyo'))
    elif isinstance(dt, str):
        try:
            parsed = pd.to_datetime(dt)
            if parsed.tzinfo is not None:
                jst_dt = parsed.astimezone(pytz.timezone('Asia/Tokyo'))
            else:
                jst_dt = pytz.timezone('Asia/Tokyo').localize(parsed)
        except Exception:
            return False, ""
    else:
        jst_dt = pytz.timezone('Asia/Tokyo').localize(dt)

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
            return True, "【超重要指標警戒】米CPI（消費者物価指数）発表前後のため、急激なボラティリティ急変を避けて見送ります"

    # 3. RBA Decision (豪中銀政策金利) - 1st Tuesday of month, 13:00 - 15:30 JST (for AUD pairs)
    if 'AUD' in pair_symbol and weekday == 1 and day <= 7:
        if 13 <= hour <= 15:
            return True, "【豪中銀(RBA)金利発表警戒】豪中銀の政策金利発表前後のため、豪ドル関連の急変動を避けて見送ります"

    # 4. Weekend close risk (Friday late night / Saturday morning)
    if weekday == 4 and (hour >= 23 and minute >= 30):
        return True, "【週末クローズ警戒】金曜深夜〜週末クローズ直前のため、週明けの窓開け（ギャップ）や流動性低下リスクを避けて見送ります"
    if weekday == 0 and hour < 7:
        return True, "【週初オープン警戒】月曜早朝の低流動性・スプレッド拡大リスクを避けて見送ります"

    return False, ""

def check_support_resistance_guard(df: pd.DataFrame, price: float, atr: float, pip_val: float) -> tuple[bool, bool, str]:
    """
    Check if price is too close to recent session support/resistance.
    Returns:
        (pass_buy, pass_sell, warning_reason)
    """
    if len(df) < 18:
        return True, True, ""

    # Look back 12 bars (approx 12 hours) and 24 bars (1 day)
    lookback = min(14, len(df) - 3)
    recent_low = float(df['Low'].iloc[-lookback-2:-2].min())
    recent_high = float(df['High'].iloc[-lookback-2:-2].max())

    # Safety buffer: 0.75 * ATR or 15 pips
    buffer = max(atr * 0.75, 15 * pip_val)
    breakout_margin = atr * 0.25

    pass_buy = True
    pass_sell = True
    warning = ""

    # Near Support: price is within buffer above recent_low, but has NOT broken below it
    if (price <= recent_low + buffer) and (price >= recent_low - breakout_margin):
        pass_sell = False
        dist_pips = (price - recent_low) / pip_val
        warning = f"【サポート接近警戒】直近安値サポート（{recent_low:.3f}付近、距離{dist_pips:.1f}pips）に近接。底値反発（バウンス）リスクが高いため売り見送り（安値売り掴み防止）"

    # Near Resistance: price is within buffer below recent_high, but has NOT broken above it
    if (price >= recent_high - buffer) and (price <= recent_high + breakout_margin):
        pass_buy = False
        dist_pips = (recent_high - price) / pip_val
        warning = f"【レジスタンス接近警戒】直近高値レジスタンス（{recent_high:.3f}付近、距離{dist_pips:.1f}pips）に近接。天井反落リスクが高いため買い見送り（高値買い掴み防止）"

    return pass_buy, pass_sell, warning

print("Testing functions defined successfully.")
