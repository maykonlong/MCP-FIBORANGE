#!/usr/bin/env python3
"""Validação 60d — perfil conservador min_score=0.55 no IBOV_M15.csv."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
IBOV_CSV = DATA / "IBOV_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


def main() -> int:
    os.environ["MOCK_DATA_CSV"] = str(IBOV_CSV)
    try:
        cfg = AgentConfig()
        cfg.min_score = 0.55
        cfg.stop_diario = 250.0
        cfg.meta_diaria = 500.0
        cfg.volume = 1
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)

    w = sum(1 for t in trades if t["resultado"] == "WIN")
    l = sum(1 for t in trades if t["resultado"] == "LOSS")
    b = len(trades) - w - l

    print("=" * 60)
    print("VALIDAÇÃO 60 DIAS — IBOV M15 @ conservador (min_score=0.55)")
    print("=" * 60)
    print(f"Período: {stats['periodo']}")
    print(f"Total trades: {len(trades)} | WIN: {w} | LOSS: {l} | BE: {b}")
    print(f"Pontos líquidos: {stats['pontos_liquido']:+.1f} | R$ {stats['brl_liquido']:+.2f}")

    by_day = {}
    for t in trades:
        d = t["gatilho"][:10]
        by_day.setdefault(d, []).append(t)

    daily_brl = {d: sum(t["brl"] for t in tl) for d, tl in by_day.items()}
    print(f"\nDias operados: {len(by_day)}")
    print(f"Melhor dia: {max(daily_brl.values()):+.2f} | Pior dia: {min(daily_brl.values()):+.2f}")
    print(f"Dias WIN: {sum(1 for v in daily_brl.values() if v > 0)} | Dias LOSS: {sum(1 for v in daily_brl.values() if v < 0)}")

    print("\nDetalhe por dia:")
    for d in sorted(by_day):
        tl = by_day[d]
        pts = sum(t["pontos"] for t in tl)
        win = sum(1 for t in tl if t["resultado"] == "WIN")
        res = "WIN" if pts > 0 else "LOSS" if pts < 0 else "BE"
        print(f"  {d}: {len(tl)} trades | {win} WIN | {pts:+.1f} pts | R$ {pts*0.20:+.2f} | {res}")

    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
