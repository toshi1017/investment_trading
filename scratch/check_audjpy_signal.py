import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from trading_engine import fetch_pair_data, compute_indicators, analyze_low_risk_signal, SUPPORTED_PAIRS

symbol = 'AUD/JPY'
df = fetch_pair_data(symbol, timeframe='1h', limit=200)
df = compute_indicators(df)

print(f"Total bars fetched: {len(df)}")
print(f"Latest bar time: {df.index[-1]}")

print("\n=== BARS FROM 2026-09-30 ONWARD ===")
entry_time = None
entry_price = 109.31400299072266
sl_price = 109.774
tp_price = 108.624

history = []

for i in range(len(df)):
    bar_time = str(df.index[i])
    if '2026-09-30' in bar_time or '2026-10-01' in bar_time:
        row = df.iloc[i]
        # Evaluate signal on the sub-dataframe up to this bar
        sub_df = df.iloc[:i+1]
        sig = analyze_low_risk_signal(sub_df, symbol)
        
        info = {
            'time': bar_time,
            'open': row['Open'],
            'high': row['High'],
            'low': row['Low'],
            'close': row['Close'],
            'action': sig['action'],
            'action_jp': sig['action_jp'],
            'confidence': sig['confidence'],
            'rsi': row['rsi'],
            'adx': row['adx'],
            'macd': row['macd_line'],
            'macd_sig': row['macd_signal'],
            'ema20': row['ema_20'],
            'ema50': row['ema_50'],
            'ema200': row['ema_200'],
            'reasons': sig['reasons']
        }
        history.append(info)
        print(f"[{bar_time}] O:{row['Open']:.3f} H:{row['High']:.3f} L:{row['Low']:.3f} C:{row['Close']:.3f} | Sig: {sig['action']} ({sig['action_jp']}) | RSI:{row['rsi']:.1f} ADX:{row['adx']:.1f} MACD:{row['macd_line']:.4f} Sig:{row['macd_signal']:.4f}")

# Simulate trade after entry at 2026-09-30 14:00 (or whichever bar triggered it)
print("\n=== TRADE SIMULATION ===")
print(f"Entry: {entry_price:.3f} (SELL), SL: {sl_price:.3f}, TP: {tp_price:.3f}")
triggered = False
sl_hit = False
tp_hit = False

for h in history:
    t = h['time']
    if '14:00' in t:
        triggered = True
        print(f"Trigger bar detected at {t} (Close: {h['close']:.3f})")
        print(f"Reasons: {h['reasons']}")
        continue
    
    if triggered:
        high = h['high']
        low = h['low']
        close = h['close']
        
        # In a SELL position:
        # High >= SL means SL is hit
        # Low <= TP means TP is hit
        if high >= sl_price and not sl_hit and not tp_hit:
            sl_hit = True
            print(f"❌ SL HIT at {t} ! High reached {high:.3f} (>= {sl_price:.3f})")
        if low <= tp_price and not tp_hit and not sl_hit:
            tp_hit = True
            print(f"🎯 TP HIT at {t} ! Low reached {low:.3f} (<= {tp_price:.3f})")
            
        pnl_pips = (entry_price - close) / 0.01  # For JPY pair, pip is 0.01
        print(f"  {t}: Close={close:.3f} (H:{high:.3f}, L:{low:.3f}) -> Floating PnL: {pnl_pips:+.1f} pips")

if not sl_hit and not tp_hit:
    print(f"\nResult: Still active or not hit. Current Close: {history[-1]['close']:.3f}, Floating PnL: {(entry_price - history[-1]['close'])/0.01:+.1f} pips")
