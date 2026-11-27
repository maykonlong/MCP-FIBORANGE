#!/usr/bin/env python3
"""
comparar_limites.py — Compara o backtest do agente FIBORANGE com diferentes
orcamentos de risco (stop_diario / meta_diaria / stop_semanal).

Mostra como os circuit breakers e o position sizing mudam o resultado.

Uso:
  python comparar_limites.py
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402

CENARIOS = [
    ("Protecao maxima (600/dia)",  600.0,  1500.0,  2000.0),
    ("Moderado (1500/dia)",       1500.0,  3000.0,  5000.0),
    ("Agressivo (2500/dia)",      2500.0,  5000.0,  8000.0),
    ("Sem limite (999999)",    999999.0, 999999.0, 9999999.0),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    base = AgentConfig()
    print("=" * 84)
    print("COMPARACAO DE ORCAMENTOS DE RISCO — AGENTE FIBORANGE (dados reais ^BVSP)")
    print(f"custo={base.custo_pts:.0f} pts/contrato | volume_max={base.volume} "
          f"| min_score={base.min_score} | canal {base.atr_min:.0f}-{base.atr_max:.0f}")
    print("=" * 84)
    hdr = (f"{'Cenario':<28} {'Trades':>6} {'WIN':>4} {'LOSS':>4} {'BE':>3} "
           f"{'Pts liq':>9} {'R$ liq':>9} {'Custos':>8} {'MaxDia':>8} {'Skips':>6}")
    print(hdr)
    print("-" * 84)
    for nome, sd, md, ss in CENARIOS:
        cfg = replace(base, stop_diario=sd, meta_diaria=md, stop_semanal=ss)
        trades, stats = run_agent_backtest(cfg)
        if not trades:
            print(f"{nome:<28} {0:>6} {'-':>4} {'-':>4} {'-':>3} "
                  f"{'-':>9} {'-':>9} {'-':>8} {'-':>8} "
                  f"{stats.get('skips', {}).get('posicao', 0):>6} posicao")
            continue
        por_dia: dict[str, float] = {}
        for t in trades:
            por_dia[t["gatilho"][:10]] = por_dia.get(t["gatilho"][:10], 0.0) + t["pontos"]
        max_dia = max(por_dia.values())
        min_dia = min(por_dia.values())
        sk = stats.get("skips", {})
        sk_txt = f"L{sk.get('limite_diario', 0)}/S{sk.get('limite_semanal', 0)}/P{sk.get('posicao', 0)}"
        print(f"{nome:<28} {len(trades):>6} {stats['wins']:>4} {stats['losses']:>4} "
              f"{stats['be']:>3} {stats['pontos_liquido']:>+9.1f} "
              f"{stats['brl_liquido']:>+9.2f} {stats.get('custos_pts', 0):>8.1f} "
              f"{min_dia:>+8.1f} {sk_txt:>12}")
        print(f"{'   -> melhor/pior dia (pts):':<28} {'':>6} {'':>4} {'':>4} {'':>3} "
              f"{max_dia:>+9.1f} {'':>9}")
    print("-" * 84)
    print("Skips: L=limite_diario S=limite_semanal P=posicao (canal > orcamento)")
    print("MaxDia = pior dia liquido (min_dia) e melhor dia (max_dia) em pts.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
