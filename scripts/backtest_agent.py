#!/usr/bin/env python3
"""
backtest_agent.py — Compara janelas horárias com o agente inteligente FIBORANGE.

Janelas avaliadas (o agente respeita os toros horários da B3):
  manha → 09:30-11:30 (janela 1)
  meio  → 10:00-12:00
  tarde → 14:00-16:30 (janela 2, abertura EUA)

Uso:
  python backtest_agent.py                # compara todas as janelas
  python backtest_agent.py --noticias     # inclui manchetes RSS ao vivo
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange import AgentConfig, buscar_noticias, run_agent_backtest  # noqa: E402

JANELAS = [
    ("09:30-11:30 (manha)", 9, 12),
    ("10:00-12:00 (meio)", 10, 12),
    ("14:00-16:30 (tarde)", 14, 17),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Comparacao de janelas — Agente FIBORANGE")
    ap.add_argument("--noticias", action="store_true", help="busca manchetes RSS ao vivo")
    args = ap.parse_args()

    print("=== AGENTE FIBORANGE — comparacao de janelas (dados reais ^BVSP) ===")
    resultados = []
    for nome, h0, h1 in JANELAS:
        trades, stats = run_agent_backtest(AgentConfig(), h0, h1)
        resultados.append((nome, trades, stats))

    print(f"\n{'Janela':<22}{'Entr':>5}{'WIN':>5}{'LOSS':>6}{'BE':>4}"
          f"{'Pts+':>10}{'Pts-':>10}{'Liquido':>11}{'R$':>9}")
    print("-" * 86)
    for nome, _tr, st in resultados:
        print(f"{nome:<22}{st['entradas']:>5}{st['wins']:>5}{st['losses']:>6}{st['be']:>4}"
              f"{st['pontos_ganhos']:>10.1f}{st['pontos_perdidos']:>10.1f}"
              f"{st['pontos_liquido']:>11.1f}{st['brl_liquido']:>9.2f}")

    melhor = max(resultados, key=lambda r: r[2]["pontos_liquido"])
    nome, trades, st = melhor
    print(f"\n--- Melhor janela: {nome} (liquido {st['pontos_liquido']:+.1f} pts) ---")
    print(f"Parciais: {st['parciais']} | Trailing: {st['trailings']} | "
          f"Filtros bloquearam: {st['skips']}")
    print("\nPor hora de gatilho:")
    for h, v in sorted(st["por_hora"].items()):
        print(f"  {h}: {v['n']:>2} entradas | {v['pts']:+9.1f} pts")

    if trades:
        print(f"\n{'Gatilho':<18}{'Entrada':<18}{'Saida':<18}{'Lado':<6}"
              f"{'Entr.':>9}{'Saida':>10}{'Pts':>10}{'Motivo':<9}{'Res':>6}")
        for t in trades:
            print(f"{t['gatilho']:<18}{t['entrada']:<18}{t['saida']:<18}{t['lado']:<6}"
                  f"{t['preco_entrada']:>9.1f}{t['preco_saida']:>10.1f}"
                  f"{t['pontos']:>10.1f}{t['motivo']:<9}{t['resultado']:>6}")

    if args.noticias:
        print("\n=== NOTICIAS DE MERCADO (RSS ao vivo) ===")
        for it in buscar_noticias()[:10]:
            tag = f" [IMPACTO: {', '.join(it['impacto'])}]" if it["impacto"] else ""
            print(f"- {it['titulo']}{tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
