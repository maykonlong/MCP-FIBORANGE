#!/usr/bin/env python3
"""
backtest_diario.py — Relatorio dia a dia do agente FIBORANGE (com custos e limites).

Mostra, para cada dia pregao: entradas, WIN/LOSS, pontos do dia (ja descontando
custos), limites diarios/semanais atingidos e o detalhe de cada trade com
MFE/MAE (melhor/pior excursao — mostra onde o trade PODIA ter saido positivo).

Uso:
  python backtest_diario.py                     # perfil conservador (padrão)
  python backtest_diario.py --perfil assertivo  # deixa o lucro correr (captura MFE)
  python backtest_diario.py --perfil equilibrado
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange import AgentConfig, perfil, run_agent_backtest  # noqa: E402


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Relatorio dia a dia — Agente FIBORANGE")
    ap.add_argument("--inicio", type=int, default=0)
    ap.add_argument("--fim", type=int, default=24)
    ap.add_argument("--perfil", default="conservador",
                    help="conservador | assertivo | equilibrado")
    ap.add_argument("--stop-dia", type=float, default=0.0)
    ap.add_argument("--meta-dia", type=float, default=0.0)
    ap.add_argument("--stop-semana", type=float, default=0.0)
    ap.add_argument("--intrabar", choices=["cons", "cor", "m5", "m1"], default="cons",
                    help="Ordem dos eventos no candle: cons (pior caso, padrão) | cor | m5 | m1")
    args = ap.parse_args()

    cfg = perfil(args.perfil)
    cfg.intrabar_modo = args.intrabar
    if args.stop_dia:
        cfg = replace(cfg, stop_diario=args.stop_dia)
    if args.meta_dia:
        cfg = replace(cfg, meta_diaria=args.meta_dia)
    if args.stop_semana:
        cfg = replace(cfg, stop_semanal=args.stop_semana)
    trades, stats = run_agent_backtest(cfg, args.inicio, args.fim)
    if not trades:
        print("Nenhum trade no periodo.")
        return 0

    custo_trade = cfg.custo_pts * cfg.volume
    limite_dia = cfg.stop_diario
    meta_dia = cfg.meta_diaria

    dias: dict[str, list[dict]] = {}
    for tr in trades:
        dias.setdefault(tr["gatilho"][:10], []).append(tr)

    print("=" * 78)
    print(f"RELATORIO DIARIO — AGENTE FIBORANGE ({args.perfil.upper()}) — dados reais ^BVSP, com custos")
    print(f"Perfil: alvo1={cfg.fib_alvo:.3f}R alvo2={cfg.fib_alvo2:.3f}R "
          f"trail_at={cfg.trail_at:.3f}R trail_dist={cfg.trail_dist:.3f}R")
    print(f"Limites: stop_diario={limite_dia:.0f} pts | meta_diaria={meta_dia:.0f} pts "
          f"| custo={custo_trade:.1f} pts/trade")
    print("=" * 78)
    for d in sorted(dias):
        tl = dias[d]
        pts = sum(t["pontos"] for t in tl)
        win = sum(1 for t in tl if t["resultado"] == "WIN")
        loss = sum(1 for t in tl if t["resultado"] == "LOSS")
        be = len(tl) - win - loss
        custo = len(tl) * custo_trade
        mfe = max(t["mfe"] for t in tl)
        flag = ""
        if pts <= -limite_dia:
            flag = "  <<< LIMITE DIARIO ATINGIDO"
        elif pts >= meta_dia:
            flag = "  >>> META DIARIA ATINGIDA"
        print(f"\n{d}  entradas={len(tl)}  WIN={win} LOSS={loss} BE={be}  "
              f"pts={pts:+.1f}  R$={pts * 0.20:+.2f}  custos={custo:.1f} pts  "
              f"melhor_MFE={mfe:+.1f}{flag}")
        for tr in tl:
            alerta = ""
            if tr["pontos"] < 0 and tr["mfe"] > 0:
                alerta = f"  <<< PODIA TER SAIDO +{tr['mfe']:.1f} pts (as {tr['melhor_hora'][-5:]})"
            print(f"   {tr['gatilho'][-5:]} {tr['lado']:<4} "
                  f"in {tr['preco_entrada']:.1f} -> out {tr['preco_saida']:.1f} "
                  f"| pts {tr['pontos']:>+8.1f} | {tr['motivo']:<8} "
                  f"| {tr['resultado']:<4} "
                  f"| MFE {tr['mfe']:>+7.1f} MAE {tr['mae']:>+7.1f}{alerta}")

    print("\n" + "=" * 78)
    print(f"TOTAL: {len(trades)} trades | WIN {stats['wins']} LOSS {stats['losses']} "
          f"| pts {stats['pontos_liquido']:+.1f} | R$ {stats['brl_liquido']:+.2f} "
          f"| custos {stats.get('custos_pts', 0):.1f} pts")
    print(f"Skips: {stats.get('skips', {})}")
    sup = stats.get("ia_supervisor", {})
    if sup:
        print(f"IA supervisora: modo={sup.get('modo')} | veto={sup.get('vetar_direcao')} "
              f"| max_trades_dia={sup.get('max_trades_dia')} | fator_vol={sup.get('fator_volume')}")
        print(f"IA observacoes: {sup.get('observacoes', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
