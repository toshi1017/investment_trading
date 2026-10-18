import sys
import os
sys.path.insert(0, os.path.abspath('.'))
from scratch.test_all_candidates import results

print("=== 全ペア結果一覧 ===")
for r in results:
    if r['trades'] > 0:
        print(f"{r['sym']:14} | ADX: {r['adx']:4.1f} | {r['trades']:2d} trades {r['wins']:2d}W {r['losses']:2d}L ({r['win_rate']:5.1f}%) | {r['pnl']:+8.1f} JPY | PF: {r['pf']:4.2f}")
