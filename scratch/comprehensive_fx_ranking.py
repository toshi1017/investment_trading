import sys, os
sys.path.append(os.path.abspath('.'))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
from trading_engine import run_backtest, SUPPORTED_PAIRS

all_candidates = [
    ('GBP/USD', 'GBPUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('AUD/JPY', 'AUDJPY=X', 0.01, 'JPY', 20.0, 2.0, 25),
    ('EUR/JPY', 'EURJPY=X', 0.01, 'JPY', 22.0, 1.8, 20),
    ('CAD/JPY', 'CADJPY=X', 0.01, 'JPY', 22.0, 1.8, 20),
    ('EUR/USD', 'EURUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('USD/JPY', 'USDJPY=X', 0.01, 'JPY', 24.0, 1.8, 20),
    ('GBP/JPY', 'GBPJPY=X', 0.01, 'JPY', 22.0, 2.0, 25),
    ('AUD/USD', 'AUDUSD=X', 0.0001, 'USD', 22.0, 1.8, 15),
    ('USD/CAD', 'USDCAD=X', 0.0001, 'CAD', 24.0, 2.0, 15),
]

for name, ticker, pip_val, quote, adx, sl_m, min_p in all_candidates:
    SUPPORTED_PAIRS[name] = {
        'ticker': ticker, 'pip_value': pip_val, 'quote_currency': quote,
        'base_currency': name.split('/')[0], 'name': name,
        'sl_multiplier': sl_m, 'min_pips': min_p, 'adx_threshold': adx,
        'asset_type': 'forex', 'decimals': 3 if quote == 'JPY' else 5,
        'leverage': 25.0, 'unit_name': '通貨'
    }

results = []
for name, ticker, pip_val, quote, adx, sl_m, min_p in all_candidates:
    try:
        bt24 = run_backtest(name, timeframe='1h', lookback=3000)
        bt12 = run_backtest(name, timeframe='1h', lookback=1500)
        results.append({
            '銘柄': name,
            '24M損益': f"¥{bt24['net_pnl']:,}",
            '24M勝率': f"{bt24['win_rate']}%",
            '24M回数': bt24['total_trades'],
            '24MPF': bt24['profit_factor'],
            '12M損益': f"¥{bt12['net_pnl']:,}",
            '12M勝率': f"{bt12['win_rate']}%",
            'raw_pnl': bt24['net_pnl']
        })
        print(f"[{name}] 24M: ¥{bt24['net_pnl']:,} ({bt24['win_rate']}%), 12M: ¥{bt12['net_pnl']:,} ({bt12['win_rate']}%)", flush=True)
    except Exception as e:
        print(f"{name} error: {e}", flush=True)

df = pd.DataFrame(results).sort_values(by='raw_pnl', ascending=False)
del df['raw_pnl']
print("\n=== 全主要FX通貨ペア バックテスト総合ランキング ===")
print(df.to_string(index=False))
