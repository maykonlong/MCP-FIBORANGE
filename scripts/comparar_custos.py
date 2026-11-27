#!/usr/bin/env python3
"""
comparar_custos.py — Mostra o resultado líquido considerando custos de
ENTRADA + SAÍDA + TAXAS (spread, corretagem, emolumentos B3 e slippage).

O WIN mini: 1 ponto = R$ 0,20. Custos reais por mini contrato (round-trip):
  - Emolumentos + taxa de registro + liquidação (B3): ~R$ 0,60
  - Corretagem: R$ 0 a R$ 1,50 (depende da corretora)
  - Spread intraday: ~1 tick = 5 pts (R$ 1,00) em horário de liquidez
  - Slippage estimado: 2 a 5 pts por lado

Cenários simulados (por trade, round-trip = entrada + saída):
  - Otimista  (9 pts  = R$ 1,80): spread 2pts + slippage 2pts + R$ 0,60 B3
  - Realista (15 pts = R$ 3,00): spread 3pts + slippage 4pts + corretagem + B3
  - Alto     (20 pts = R$ 4,00): spread 5pts + slippage 6pts + corretagem + B3

Uso:
  python comparar_custos.py --perfil assertivo
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange import perfil, run_agent_backtest  # noqa: E402

CEN = [
    ("Otimista (9 pts)", 9.0),
    ("Realista (15 pts)", 15.0),
    ("Alto (20 pts)", 20.0),
    ("Muito alto (30 pts)", 30.0),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Compara resultado com diferentes taxas")
    ap.add_argument("--perfil", default="assertivo")
    args = ap.parse_args()

    base = perfil(args.perfil)
    print("=" * 92)
    print(f"RESULTADO LIQUIDO POR NIVEL DE TAXA — perfil {args.perfil.upper()} "
          f"(60 dias, custos ENTRADA+SAIDA+TAXAS)")
    print(f"Volume: {base.volume} mini WIN | 1 pt = R$ 0,20 | "
          f"Trades do perfil (sem taxa): ver coluna 'Trade bruto'")
    print("=" * 92)
    print(f"{'Taxa/trade':<22}{'Trades':>7}{'WIN':>5}{'LOSS':>5}{'Bruto R$':>10}"
          f"{'Taxas R$':>10}{'LIQUIDO R$':>12}{'Liq/trade':>10}")
    print("-" * 92)

    # primeiro: bruto SEM custo (custo_pts=0) p/ referência
    cfg0 = replace(base, custo_pts=0.0)
    t0, s0 = run_agent_backtest(cfg0)
    bruto = s0["brl_liquido"]
    n = len(t0)

    for nome, custo in CEN:
        cfg = replace(base, custo_pts=custo, volume=base.volume)
        trades, stats = run_agent_backtest(cfg)
        custo_total = stats.get("custos_pts", 0) * 0.20  # pts -> R$
        print(f"{nome:<22}{len(trades):>7}{stats['wins']:>5}{stats['losses']:>5}"
              f"{bruto:>10.2f}{custo_total:>10.2f}{stats['brl_liquido']:>12.2f}"
              f"{stats['brl_liquido']/max(1,len(trades)):>10.2f}")

    print("-" * 92)
    print("Detalhe do custo/trade (mini WIN):")
    print("  Emolumentos+registro+liquidação B3: ~R$ 0,60/trade")
    print("  Corretagem (depende da corretora): R$ 0 - 1,50/trade")
    print("  Spread intraday: ~1 tick (5 pts = R$ 1,00) por lado")
    print("  Slippage médio estimado: 2-6 pts por trade")
    return 0


if __name__ == "__main__":
    sys.exit(main())