#!/usr/bin/env python3
"""relatorio_janela.py — Relatório consolidado dos últimos N dias úteis.

Roda o motor FIBORANGE sobre um CSV M15 (formato time,open,high,low,close,volume)
e mostra o resultado dia a dia (incluindo dias sem trade), totais, drawdown e
detalhe dos trades da janela.

Uso:
  python scripts/relatorio_janela.py --dias 10
  python scripts/relatorio_janela.py --dias 10 --perfil conservador_55
  python scripts/relatorio_janela.py --csv data/WIN$N_M15.csv --dias 20 --min-score 0.50
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
CSV_PADRAO = BASE / "data" / "WIN$N_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import perfil, run_agent_backtest  # noqa: E402


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Relatório dos últimos N dias úteis (FIBORANGE)")
    ap.add_argument("--csv", default=str(CSV_PADRAO), help="CSV M15 (padrão: data/WIN$N_M15.csv)")
    ap.add_argument("--dias", type=int, default=10, help="Número de dias úteis da janela (padrão: 10)")
    ap.add_argument("--perfil", default="equilibrado_50", help="Perfil de risco (padrão: equilibrado_50)")
    ap.add_argument("--min-score", type=float, default=None,
                    help="Sobrescreve o min_score do perfil")
    ap.add_argument("--ponto-real", type=float, default=0.20,
                    help="Valor em R$ por ponto do contrato (padrão: 0.20)")
    ap.add_argument("--intrabar", choices=["cons", "cor", "m5", "m1"], default="cons",
                    help="Ordem dos eventos no candle: cons (pior caso, padrão) | "
                         "cor (heurística) | m5 (dados M5) | m1 (M1 com fallback M5)")
    ap.add_argument("--saida", default="-", help="Arquivo de saída (padrão: stdout)")
    return ap.parse_args()


def datas_do_csv(csv_path: Path) -> list[str]:
    datas: set[str] = set()
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            t = (row.get("time") or row.get("Time") or "").strip()
            if t:
                datas.add(t[:10])
    return sorted(datas)


def rodar(csv_path: Path, perfil_nome: str, min_score: float | None,
          intrabar: str = "cons") -> tuple[list[dict], dict, list[str]]:
    cfg = perfil(perfil_nome)
    if min_score is not None:
        cfg.min_score = min_score
    cfg.intrabar_modo = intrabar
    os.environ["MOCK_DATA_CSV"] = str(csv_path)
    try:
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)
    return trades, stats, datas_do_csv(csv_path)


def gerar_relatorio(trades: list[dict], stats: dict, datas: list[str], perfil_nome: str,
                    dias: int, ponto_real: float = 0.20) -> str:
    janela = datas[-dias:] if dias > 0 else datas
    if not janela:
        return "Nenhum candle encontrado no CSV."

    por_dia: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        por_dia[t["gatilho"][:10]].append(t)

    linhas: list[str] = []
    linhas.append("=" * 78)
    linhas.append(f"FIBORANGE — ÚLTIMOS {len(janela)} DIAS ÚTEIS | perfil={perfil_nome}")
    linhas.append(f"CSV: {stats.get('periodo', '?')} | janela: {janela[0]} -> {janela[-1]}")
    linhas.append(f"pontos/R$ por ponto: {ponto_real:.2f}")
    linhas.append("=" * 78)
    linhas.append(f"{'Data':12s} | {'Trades':>6s} | {'WIN':>4s} | {'LOSS':>4s} | {'BE':>3s} | "
                  f"{'Pts':>9s} | {'R$':>10s} | Resultado")
    linhas.append("-" * 78)

    total_n = total_w = total_l = total_be = 0
    total_pts = 0.0
    diario: list[tuple[str, float]] = []
    for dia in janela:
        ts = por_dia.get(dia, [])
        w = sum(1 for t in ts if t["resultado"] == "WIN")
        l = sum(1 for t in ts if t["resultado"] == "LOSS")
        be = len(ts) - w - l
        pts = sum(t["pontos"] for t in ts)
        brl = pts * ponto_real
        diario.append((dia, brl))
        total_n += len(ts)
        total_w += w
        total_l += l
        total_be += be
        total_pts += pts
        if not ts:
            res = "SEM TRADE"
        elif brl > 0:
            res = "WIN"
        elif brl < 0:
            res = "LOSS"
        else:
            res = "BE"
        linhas.append(f"{dia:12s} | {len(ts):>6d} | {w:>4d} | {l:>4d} | {be:>3d} | "
                      f"{pts:>+9.1f} | {brl:>+10.2f} | {res}")

    detalhes = [t for d in janela for t in por_dia.get(d, [])]
    gross_win = sum(t["pontos"] for t in detalhes if t["pontos"] > 0)
    gross_loss = sum(t["pontos"] for t in detalhes if t["pontos"] < 0)
    pf = (gross_win / abs(gross_loss)) if gross_loss < 0 else None
    pf_txt = "∞" if pf is None and gross_win > 0 else (f"{pf:.2f}" if pf is not None else "-")
    exp_r = (sum(t.get("r_multiplo", 0.0) for t in detalhes) / len(detalhes)
             if detalhes else 0.0)
    win_rate = 100.0 * total_w / total_n if total_n else 0.0

    linhas.append("-" * 78)
    linhas.append(f"{'TOTAL':12s} | {total_n:>6d} | {total_w:>4d} | {total_l:>4d} | {total_be:>3d} | "
                  f"{total_pts:>+9.1f} | {total_pts * ponto_real:>+10.2f} |")
    linhas.append(f"WIN rate: {win_rate:.1f}% | Profit factor: {pf_txt} | "
                  f"Expectancy: {exp_r:+.2f}R | Resultados por motivo: "
                  + (str(dict(sorted(Counter(t['motivo'] for t in detalhes).items()))) if detalhes else "{}"))
    linhas.append("")

    pior = min(diario, key=lambda x: x[1])
    melhor = max(diario, key=lambda x: x[1])
    soma_perdas = sum(v for _, v in diario if v < 0)
    cum = pico = max_dd = 0.0
    seq = atual = 0
    for _, v in diario:
        cum += v
        pico = max(pico, cum)
        max_dd = max(max_dd, pico - cum)
        atual = atual + 1 if v < 0 else 0
        seq = max(seq, atual)
    linhas.append(f"Pior dia: {pior[1]:+.2f} ({pior[0]}) | Melhor dia: {melhor[1]:+.2f} ({melhor[0]})")
    linhas.append(f"Soma das perdas (dias negativos): {soma_perdas:+.2f}")
    linhas.append(f"Max drawdown (pico->vale): {max_dd:.2f} | Maior sequencia de dias negativos: {seq}")
    dias_com_trade = sum(1 for d in janela if por_dia.get(d))
    linhas.append(f"Dias com trade: {dias_com_trade} | Dias sem trade: {len(janela) - dias_com_trade}")

    if detalhes:
        linhas.append("")
        linhas.append("Detalhe dos trades na janela:")
        for t in detalhes:
            linhas.append(
                f"  {t['gatilho']} {t['lado']:<4s} in {t['preco_entrada']:.1f} "
                f"out {t['preco_saida']:.1f} | {t['pontos']:+.1f} pts | "
                f"R$ {t['pontos'] * ponto_real:+.2f} | {t['motivo']:<8s} | {t['resultado']}"
            )
    linhas.append("=" * 78)
    return "\n".join(linhas)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    args = parse_args()
    csv_path = Path(args.csv)
    if not csv_path.exists():
        print(f"[ERRO] CSV não encontrado: {csv_path}", file=sys.stderr)
        return 1
    if args.dias < 1:
        print("[ERRO] --dias deve ser >= 1", file=sys.stderr)
        return 1

    trades, stats, datas = rodar(csv_path, args.perfil, args.min_score, args.intrabar)
    rel = gerar_relatorio(trades, stats, datas, args.perfil, args.dias, args.ponto_real)

    if args.saida == "-":
        print(rel)
    else:
        Path(args.saida).write_text(rel + "\n", encoding="utf-8")
        print(f"Relatório salvo em: {args.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
