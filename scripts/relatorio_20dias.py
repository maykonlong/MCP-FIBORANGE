#!/usr/bin/env python3
"""relatorio_20dias.py — Relatório detalhado dos últimos 20 dias úteis
para min_score 0.55, 0.50 e 0.45 no perfil conservador.

Usa o CSV atual data/WIN$N_M15.csv (dados ^BVSP M15).
"""
from __future__ import annotations

import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
WIN_CSV = DATA / "WIN$N_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


def run_cfg(csv_path: str, min_score: float):
    os.environ["MOCK_DATA_CSV"] = str(csv_path)
    try:
        cfg = AgentConfig()
        cfg.min_score = min_score
        cfg.stop_diario = 250.0
        cfg.meta_diaria = 500.0
        cfg.volume = 1
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)
    return trades, stats


def get_last_20_business_days(trades):
    """Retorna os últimos 20 dias úteis que têm trades."""
    by_day = defaultdict(list)
    for t in trades:
        d = t["gatilho"][:10]
        by_day[d].append(t)
    sorted_days = sorted(by_day.keys(), reverse=True)
    return sorted_days[:20]


def print_report(min_score: float, trades):
    days = get_last_20_business_days(trades)
    if not days:
        print(f"\n=== min_score={min_score} ===")
        print("Nenhum trade nos dados.")
        return

    print(f"\n{'='*90}")
    print(f"RELATÓRIO DOS ÚLTIMOS 20 DIAS ÚTEIS — min_score={min_score}")
    print(f"Perfil conservador: stop_diario=250 pts (R$50) | meta_diaria=500 pts (R$100) | volume=1")
    print(f"{'='*90}")

    # Cabeçalho
    print(f"{'Data':12s} | {'N':>3s} | {'WIN':>3s} | {'LOSS':>4s} | {'BE':>2s} | "
          f"{'Pts':>9s} | {'R$':>10s} | {'Resultado':>8s}")
    print("-" * 90)

    total_pts = 0.0
    total_wins = total_losses = total_be = total_trades = 0

    for day in reversed(days):  # ordem cronológica
        tl = trades if False else [t for t in trades if t["gatilho"][:10] == day]
        # Re-filtrar por dia
        tl = [t for t in trades if t["gatilho"][:10] == day]
        if not tl:
            continue

        w = sum(1 for t in tl if t["resultado"] == "WIN")
        l = sum(1 for t in tl if t["resultado"] == "LOSS")
        be = len(tl) - w - l
        pts = sum(t["pontos"] for t in tl)
        brl = pts * 0.20
        res = "WIN" if pts > 0 else "LOSS" if pts < 0 else "BE"

        total_pts += pts
        total_wins += w
        total_losses += l
        total_be += be
        total_trades += len(tl)

        print(f"{day:12s} | {len(tl):>3d} | {w:>3d} | {l:>4d} | {be:>2d} | "
              f"{pts:>+9.1f} | {brl:>+10.2f} | {res:>8s}")

        # Detalhe dos trades do dia
        for t in tl:
            print(f"    {t['gatilho'][11:16]:5s} {t['lado']:<4s} "
                  f"in {t['preco_entrada']:>10.1f} out {t['preco_saida']:>10.1f} "
                  f"| {t['pontos']:>+7.1f} pts | {t['brl']:>+7.2f} R$ | "
                  f"{t['motivo']:<8s} | {t['resultado']}")

    # Resumo
    print("-" * 90)
    print(f"{'TOTAL':12s} | {total_trades:>3d} | {total_wins:>3d} | {total_losses:>4d} | {total_be:>2d} | "
          f"{total_pts:>+9.1f} | {total_pts*0.20:>+10.2f} |")

    # Estatísticas de perda
    daily_brl = {}
    for t in trades:
        d = t["gatilho"][:10]
        daily_brl.setdefault(d, 0.0)
        daily_brl[d] += t["brl"]

    loss_days = [v for v in daily_brl.values() if v < 0]
    if loss_days:
        print(f"\nPior dia: {min(daily_brl.values()):+.2f} | Melhor dia: {max(daily_brl.values()):+.2f}")
        print(f"Dias com perda: {len(loss_days)} | Soma das perdas: {sum(loss_days):+.2f}")

        # Drawdown
        cum = peak = max_dd = 0.0
        for d in sorted(daily_brl):
            cum += daily_brl[d]
            if cum > peak:
                peak = cum
            dd = peak - cum
            if dd > max_dd:
                max_dd = dd
        print(f"Max drawdown (pico→vale): {max_dd:+.2f}")

    print(f"{'='*90}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    if not WIN_CSV.exists():
        print(f"ERRO: {WIN_CSV} não existe.")
        return 1

    for ms in [0.55, 0.50, 0.45]:
        trades, stats = run_cfg(str(WIN_CSV), ms)
        print_report(ms, trades)

    return 0


if __name__ == "__main__":
    sys.exit(main())