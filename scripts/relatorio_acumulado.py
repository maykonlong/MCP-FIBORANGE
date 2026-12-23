#!/usr/bin/env python3
"""
relatorio_acumulado.py — Relatorio COMPLETO dia a dia com tabela de ACUMULADO.

Gera um arquivo UTF-8 (logs/relatorio_<perfil>.txt) com:
  - resumo geral
  - tabela dia a dia: entrada/saida, pts, R$, motivo, resultado
  - tabela de ACUMULADO: resultado do dia + saldo acumulado (pts e R$)
  - estatisticas

Uso:
  python relatorio_acumulado.py --perfil assertivo
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange import perfil, run_agent_backtest  # noqa: E402

BASE = Path(__file__).resolve().parent.parent
LOG_DIR = BASE / "logs"


def main() -> int:
    ap = argparse.ArgumentParser(description="Relatorio completo com acumulado")
    ap.add_argument("--perfil", default="conservador",
                    help="conservador | assertivo | equilibrado")
    ap.add_argument("--inicio", type=int, default=0)
    ap.add_argument("--fim", type=int, default=24)
    ap.add_argument("--intrabar", choices=["cons", "cor", "m5", "m1"], default="cons",
                    help="Ordem dos eventos no candle (padrão: cons)")
    args = ap.parse_args()

    cfg = perfil(args.perfil)
    cfg.intrabar_modo = args.intrabar
    trades, stats = run_agent_backtest(cfg, args.inicio, args.fim)

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    out = LOG_DIR / f"relatorio_{args.perfil}.txt"
    L: list[str] = []

    def p(s: str = "") -> None:
        L.append(s)

    p("=" * 92)
    p(f"RELATORIO COMPLETO — AGENTE FIBORANGE ({args.perfil.upper()})")
    p(f"Periodo: {stats['periodo']} ({stats['candles']} candles M15)")
    p(f"Perfil: alvo1={cfg.fib_alvo:.3f}R alvo2={cfg.fib_alvo2:.3f}R "
      f"trail_at={cfg.trail_at:.3f}R trail_dist={cfg.trail_dist:.3f}R "
      f"stop_diario={cfg.stop_diario:.0f}pts meta_diaria={cfg.meta_diaria:.0f}pts "
      f"stop_semanal={cfg.stop_semanal:.0f}pts")
    p(f"Custo por trade: {cfg.custo_pts * cfg.volume:.1f} pts | volume: {cfg.volume}")
    p("=" * 92)

    # agrupa por dia
    dias: dict[str, list[dict]] = {}
    for tr in trades:
        dias.setdefault(tr["gatilho"][:10], []).append(tr)

    acum_pts = 0.0
    acum_brl = 0.0
    p("")
    p("### TABELA DIA A DIA (entrada -> saida) ###")
    p(f"{'Dia':<12}{'Hr':>5} {'Lado':<5} {'Entrada':>10} {'Saida':>10} "
      f"{'Pts':>9} {'R$':>8} {'Motivo':<9} {'Res':<5} {'MFE':>7}")
    p("-" * 92)
    for d in sorted(dias):
        tl = dias[d]
        dpts = sum(t["pontos"] for t in tl)
        dbrl = sum(t["brl"] for t in tl)
        acum_pts += dpts
        acum_brl += dbrl
        # linha resumo do dia
        for i, tr in enumerate(tl):
            if i == 0:
                p(f"{d:<12}{tr['gatilho'][11:16]:>5} {tr['lado']:<5} "
                  f"{tr['preco_entrada']:>10.1f} {tr['preco_saida']:>10.1f} "
                  f"{tr['pontos']:>+9.1f} {tr['brl']:>+8.2f} "
                  f"{tr['motivo']:<9} {tr['resultado']:<5} {tr['mfe']:>+7.1f}")
            else:
                p(f"{'':<12}{tr['gatilho'][11:16]:>5} {tr['lado']:<5} "
                  f"{tr['preco_entrada']:>10.1f} {tr['preco_saida']:>10.1f} "
                  f"{tr['pontos']:>+9.1f} {tr['brl']:>+8.2f} "
                  f"{tr['motivo']:<9} {tr['resultado']:<5} {tr['mfe']:>+7.1f}")
        flag = ""
        if dpts <= -cfg.stop_diario:
            flag = "  <<< LIMITE DIARIO"
        elif dpts >= cfg.meta_diaria:
            flag = "  >>> META DIARIA"
        p(f"{'':<12}{'':>5} {'':<5} {'DIA:':>10} {dpts:>+10.1f} {dbrl:>+8.2f}{flag}")

    p("")
    p("### TABELA DE ACUMULADO ###")
    p(f"{'Dia':<12}{'Pts dia':>10}{'R$ dia':>10}{'Pts acum':>12}{'R$ acum':>12}")
    p("-" * 60)
    acum_pts = 0.0
    acum_brl = 0.0
    for d in sorted(dias):
        tl = dias[d]
        dpts = sum(t["pontos"] for t in tl)
        dbrl = sum(t["brl"] for t in tl)
        acum_pts += dpts
        acum_brl += dbrl
        p(f"{d:<12}{dpts:>+10.1f}{dbrl:>+10.2f}{acum_pts:>+12.1f}{acum_brl:>+12.2f}")

    p("")
    p("### RESUMO GERAL ###")
    p(f"Trades: {len(trades)} | WIN {stats['wins']} | LOSS {stats['losses']} | "
      f"BE {stats['be']} | Acerto: {stats['wins']/max(1,len(trades))*100:.1f}%")
    p(f"Pts ganhos: {stats['pontos_ganhos']} | Pts perdidos: {stats['pontos_perdidos']}")
    p(f"Pts liquidos: {stats['pontos_liquido']} | R$ liquidos: {stats['brl_liquido']}")
    p(f"Custos: {stats.get('custos_pts', 0)} pts")
    p(f"Parciais: {stats.get('parciais', 0)} | Trailing: {stats.get('trailings', 0)}")
    p(f"Skips: {stats.get('skips', {})}")
    p(f"IA supervisora: {stats.get('ia_supervisor', {})}")

    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"[OK] Relatorio salvo em: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
