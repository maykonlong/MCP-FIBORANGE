#!/usr/bin/env python3
"""analise_semana.py — Análise da semana: perfil conservador no IBOV (^BVSP) M15.

Roda o backtest conservador (min_score=0.55, stop R$ 50, meta R$ 100, vol 1)
sobre os dados mais recentes de data/WIN$N_M15.csv (baixe antes com
baixar_dados_yahoo.py --range 1wk) e imprime um relatório resumido da semana:
trades por dia, WIN/LOSS, P&L em pontos e R$, limites atingidos.

Uso:
    python analise_semana.py
"""
from __future__ import annotations

import csv
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
DATA_DIR = BASE / "data"
WIN_CSV = DATA_DIR / "WIN$N_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import perfil, run_agent_backtest  # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if not WIN_CSV.exists():
        print(f"ERRO: {WIN_CSV} não existe. Baixe antes com baixar_dados_yahoo.py --range 1wk")
        return 1

    # Estatísticas brutais dos candles da semana (sem filtro)
    with open(WIN_CSV, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        print("ERRO: CSV vazio.")
        return 1

    first, last = rows[0], rows[-1]
    closes = [float(r["close"]) for r in rows]
    highs = [float(r["high"]) for r in rows]
    lows = [float(r["low"]) for r in rows]
    week_ret = (closes[-1] / closes[0] - 1) * 100 if closes[0] else 0.0
    print("=" * 78)
    print("ANÁLISE DA SEMANA — IBOV (^BVSP) M15 @ perfil conservador")
    print("=" * 78)
    print(f"Período dos candles : {first['time']} -> {last['time']}")
    print(f"Candles             : {len(rows)}")
    print(f"Open (1o candle)    : {float(first['open']):,.1f}")
    print(f"Close (último)      : {closes[-1]:,.1f}")
    print(f"Retorno da semana   : {week_ret:+.2f}%")
    print(f"Máxima intraday     : {max(highs):,.1f}")
    print(f"Mínima intraday     : {min(lows):,.1f}")
    print(f"Range total         : {max(highs) - min(lows):,.1f} pts")
    print()

    # Perfil conservador DOCUMENTADO: min_score=0.55, stop R$ 50, meta R$ 100, vol 1
    cfg = perfil("conservador")
    cfg.min_score = 0.55
    cfg.stop_diario = 250.0
    cfg.meta_diaria = 500.0
    cfg.volume = 1
    os.environ["MOCK_DATA_CSV"] = str(WIN_CSV)
    try:
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)

    print(f"Perfil: min_score={cfg.min_score} | stop_diario={cfg.stop_diario:.0f} pts "
          f"(R$ {cfg.stop_diario * 0.20:.2f}) | meta_diaria={cfg.meta_diaria:.0f} pts "
          f"(R$ {cfg.meta_diaria * 0.20:.2f}) | volume={cfg.volume}")
    print(f"Período backtest  : {stats['periodo']} ({stats['candles']} candles)")
    print()

    if not trades:
        print("Nenhum trade gerado na semana com o perfil conservador.")
        print(f"Skips: {stats.get('skips', {})}")
        return 0

    by_day: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        by_day[t["gatilho"][:10]].append(t)

    print(f"{'Data':12s} | {'Trades':>6s} | {'WIN':>4s} | {'LOSS':>4s} | {'BE':>3s} | "
          f"{'Pts':>9s} | {'R$':>10s} | Resultado")
    print("-" * 78)
    total_pts = 0.0
    for day in sorted(by_day):
        tl = by_day[day]
        w = sum(1 for t in tl if t["resultado"] == "WIN")
        l = sum(1 for t in tl if t["resultado"] == "LOSS")
        be = len(tl) - w - l
        pts = sum(t["pontos"] for t in tl)
        total_pts += pts
        res = "WIN" if pts > 0 else "LOSS" if pts < 0 else "BE"
        print(f"{day:12s} | {len(tl):>6d} | {w:>4d} | {l:>4d} | {be:>3d} | "
              f"{pts:>+9.1f} | {pts * 0.20:>+10.2f} | {res}")
        for t in tl:
            print(f"    {t['gatilho'][-5:]} {t['lado']:<4} in {t['preco_entrada']:.1f} "
                  f"-> out {t['preco_saida']:.1f} | {t['pontos']:+.1f} pts | "
                  f"R$ {t['brl']:+.2f} | {t['motivo']:<8} | {t['resultado']}")

    wins = sum(1 for t in trades if t["resultado"] == "WIN")
    losses = sum(1 for t in trades if t["resultado"] == "LOSS")
    bes = len(trades) - wins - losses
    daily_brl = {d: sum(t["brl"] for t in tl) for d, tl in by_day.items()}

    print("-" * 78)
    print(f"TOTAL SEMANA      : {len(trades)} trades | WIN {wins} | LOSS {losses} | BE {bes}")
    print(f"Pontos líquidos   : {total_pts:+.1f} pts")
    print(f"R$ líquidos       : {total_pts * 0.20:+.2f}")
    if daily_brl:
        print(f"Melhor dia (R$)   : {max(daily_brl.values()):+.2f} ({max(daily_brl, key=daily_brl.get)})")
        print(f"Pior dia (R$)     : {min(daily_brl.values()):+.2f} ({min(daily_brl, key=daily_brl.get)})")
        print(f"Dias operados     : {len(daily_brl)} | dias WIN: "
              f"{sum(1 for v in daily_brl.values() if v > 0)} | dias LOSS: "
              f"{sum(1 for v in daily_brl.values() if v < 0)}")
    print(f"Skips             : {stats.get('skips', {})}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
