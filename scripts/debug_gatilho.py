#!/usr/bin/env python3
"""Debug: verifica qualidade dos dados e contagem de gatilhos por dia."""
import sys
from datetime import datetime
from pathlib import Path

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_fiborange_mcp import _load_or_generate  # noqa: E402

candles = _load_or_generate()
n = len(candles)
print(f"total: {n}")
print(f"primeiro: {candles[0]}")
print(f"ultimo:   {candles[-1]}")

# estatisticas de variacao
ranges = [c.high - c.low for c in candles]
print(f"range medio por candle: {sum(ranges)/n:.1f} pts")
print(f"range maximo: {max(ranges):.1f} | minimo: {min(ranges):.1f}")

# contagem de closes que rompem o canal de 20
gatilhos = 0
for i in range(20, n):
    w = candles[i - 20:i]
    hi = max(x.high for x in w)
    lo = min(x.low for x in w)
    if candles[i].close > hi or candles[i].close < lo:
        gatilhos += 1
print(f"closes fora do canal de 20 (todo o dia): {gatilhos}")

# gatilhos por dia
from collections import Counter
por_dia = Counter()
for i in range(20, n):
    w = candles[i - 20:i]
    hi = max(x.high for x in w)
    lo = min(x.low for x in w)
    if candles[i].close > hi or candles[i].close < lo:
        por_dia[candles[i].time[:10]] += 1
for d, q in sorted(por_dia.items()):
    print(f"  {d}: {q} gatilhos")

# janela 10h-12h
g_janela = 0
for i in range(20, n):
    hh = candles[i].time[11:13]
    if not ("10" <= hh < "12"):
        continue
    w = candles[i - 20:i]
    hi = max(x.high for x in w)
    lo = min(x.low for x in w)
    if candles[i].close > hi or candles[i].close < lo:
        g_janela += 1
print(f"gatilhos na janela 10h-12h: {g_janela}")
