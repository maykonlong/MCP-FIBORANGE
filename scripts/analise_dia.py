#!/usr/bin/env python3
"""analise_dia.py — Relatório do dia informado (default: 2026-12-09).

Roda o backtest conservador (min_score=0.55, stop_diario=250 pts=R$50,
meta_diaria=500 pts=R$100, volume=1) sobre o CSV atual em data/WIN$N_M15.csv
e mostra os trades do dia solicitado.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
WIN_CSV = DATA / "WIN$N_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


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

    # Perfil conservador documentado
    cfg = AgentConfig()
    cfg.min_score = 0.55
    cfg.stop_diario = 250.0
    cfg.meta_diaria = 500.0
    cfg.volume = 1

    import os
    os.environ["MOCK_DATA_CSV"] = str(WIN_CSV)
    try:
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)

    # dia alvo (default: hoje do arquivo)
    if len(sys.argv) > 1:
        dia_alvo = sys.argv[1]
    else:
        dias = sorted({t["gatilho"][:10] for t in trades})
        dia_alvo = dias[-1] if dias else None

    if dia_alvo is None:
        print("Nenhum trade encontrado.")
        return 0

    print("=" * 70)
    print(f"RESULTADO DO DIA {dia_alvo} — perfil conservador")
    print(f"min_score={cfg.min_score} | stop_diario={cfg.stop_diario} pts | "
          f"meta_diaria={cfg.meta_diaria} pts | volume={cfg.volume}")
    print("=" * 70)

    dl = [t for t in trades if t["gatilho"][:10] == dia_alvo]
    if not dl:
        print(f"Nenhum trade neste dia.")
        return 0

    print(f"{'Time':8s} {'Lado':<4s} {'In':>12s} {'Out':>12s} {'Mec':<8s} {'Pts':>9s} {'R$':>9s} {'Resultado'}")
    print("-" * 70)
    total_pts = 0.0
    for t in dl:
        total_pts += t["pontos"]
        res = t["resultado"]
        print(f"{t['gatilho'][11:16]:8s} {t['lado']:<4s} {t['preco_entrada']:>12.1f} {t['preco_saida']:>12.1f} {t['motivo']:<8s} {t['pontos']:>+9.1f} {t['brl']:>+9.2f} {res}")

    wins = sum(1 for t in dl if t["resultado"] == "WIN")
    losses = sum(1 for t in dl if t["resultado"] == "LOSS")
    bes = len(dl) - wins - losses
    print("-" * 70)
    print(f"Trades: {len(dl)} | WIN: {wins} | LOSS: {losses} | BE: {bes}")
    print(f"Pontos do dia: {total_pts:+.1f} | R$ do dia: {total_pts * 0.20:+.2f}")
    print(f"Limites do dia: stop_diario=R$50.00 | meta_diaria=R$100.00")
    if total_pts < -cfg.stop_diario:
        print("AVISO: dia abaixo do stop diário")
    if total_pts >= cfg.meta_diaria:
        print("AVISO: meta diária atingida")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
