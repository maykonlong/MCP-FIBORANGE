#!/usr/bin/env python3
"""
relatorio_trades.py — Gera relatório de trades no formato solicitado.
Saída: texto pronto para copiar/colar em mensagens.
Uso:
  python scripts/relatorio_trades.py --trades trades.csv --ativo "Dólar" --min-score 0.50
  python scripts/relatorio_trades.py --trades trades.csv --ativo "WIN" --min-score 0.55 --ponto-real 0.20
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

# Valor por ponto do contrato (padrão: WIN mini = R$ 0,20/pt).
# Use --ponto-real para sobrescrever (ex.: WDO = R$ 10,00/pt no contrato cheio).
PONTO_REAL = 0.20


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Relatório de trades estilo 'quadro'")
    ap.add_argument("--trades", required=True, help="CSV: data,ativo,min_score,pontos,resultado")
    ap.add_argument("--ativo", default="Dólar", help="Nome do ativo no cabeçalho")
    ap.add_argument("--min-score", type=float, default=0.50, help="Score usado no título")
    ap.add_argument("--ponto-real", type=float, default=PONTO_REAL,
                    help="Valor em R$ por ponto do contrato (padrão: 0.20)")
    ap.add_argument("--saida", default="-", help="Arquivo de saída (padrão: stdout)")
    return ap.parse_args()


def ler_trades(caminho: Path) -> list[dict]:
    trades = []
    with open(caminho, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            trades.append({
                "data": row["data"].strip(),
                "ativo": row["ativo"].strip(),
                "min_score": float(row["min_score"]),
                "pontos": float(row["pontos"]),
                "resultado": row["resultado"].strip().upper(),  # WIN/LOSS/BE
            })
    return trades


def agrupar_por_data(trades: list[dict]) -> dict[str, list[dict]]:
    por_data = defaultdict(list)
    for t in trades:
        por_data[t["data"]].append(t)
    return dict(sorted(por_data.items()))


def linha_data(data: str, ts: list[dict], ponto_real: float = PONTO_REAL) -> str:
    n_trades = len(ts)
    wins = sum(1 for t in ts if t["resultado"] == "WIN")
    losses = sum(1 for t in ts if t["resultado"] == "LOSS")
    bes = sum(1 for t in ts if t["resultado"] == "BE")
    pts = sum(t["pontos"] for t in ts)
    reais = pts * ponto_real
    status = "SEM TRADE" if n_trades == 0 else ("WIN" if reais > 0 else ("LOSS" if reais < 0 else "BE"))
    return (
        f"{data}\t{n_trades}\t{wins}\t{losses}\t{bes}\t"
        f"{pts:+,.1f}\t{reais:+,.2f}\t{status}"
    )


def gerar_relatorio(trades: list[dict], ativo: str, min_score: float,
                    ponto_real: float = PONTO_REAL) -> str:
    por_data = agrupar_por_data(trades)

    linhas_datas = [linha_data(d, ts, ponto_real) for d, ts in por_data.items()]

    total_trades = len(trades)
    total_wins = sum(1 for t in trades if t["resultado"] == "WIN")
    total_losses = sum(1 for t in trades if t["resultado"] == "LOSS")
    total_bes = sum(1 for t in trades if t["resultado"] == "BE")
    total_pts = sum(t["pontos"] for t in trades)
    total_reais = total_pts * ponto_real

    # Dias com trade
    dias_com_trade = [d for d, ts in por_data.items() if ts]
    resultados_dia = []
    for d in dias_com_trade:
        ts = por_data[d]
        r = sum(t["pontos"] for t in ts) * ponto_real
        resultados_dia.append((d, r))

    pior_dia = min(resultados_dia, key=lambda x: x[1]) if resultados_dia else ("—", 0.0)
    melhor_dia = max(resultados_dia, key=lambda x: x[1]) if resultados_dia else ("—", 0.0)
    soma_perdas = sum(r for _, r in resultados_dia if r < 0)
    dd_max = 0.0
    acumulado = pico = 0.0
    seq_neg = 0
    seq_atual = 0
    for d in sorted(por_data.keys()):
        r = sum(t["pontos"] for t in por_data[d]) * ponto_real
        acumulado += r
        pico = max(pico, acumulado)
        dd_max = max(dd_max, pico - acumulado)
        if r < 0:
            seq_atual += 1
            seq_neg = max(seq_neg, seq_atual)
        else:
            seq_atual = 0

    linhas = []
    linhas.append(f"💵 Quadro 1 — {ativo} min_score={min_score:.2f} → {total_reais:+,.2f} ({total_trades} trades, {total_losses} LOSS)")
    linhas.append("Data\tTrades\tWIN\tLOSS\tBE\tPts\tR$\tResultado")
    linhas.extend(linhas_datas)
    linhas.append(f"TOTAL (janela)\t{total_trades}\t{total_wins}\t{total_losses}\t{total_bes}\t{total_pts:+,.1f}\t{total_reais:+,.2f}\t")
    linhas.append(
        f"Pior dia: {'−R$ ' if pior_dia[1] < 0 else '+R$ '}{abs(pior_dia[1]):,.2f} ({pior_dia[0] if pior_dia[0] != '—' else '—'}) · "
        f"Melhor dia: {'+R$ ' if melhor_dia[1] > 0 else '−R$ '}{abs(melhor_dia[1]):,.2f} · "
        f"Soma das perdas: {soma_perdas:+,.2f} · DD máx: R$ {dd_max:,.2f} · Sequência negativa: {seq_neg}"
    )
    linhas.append("")
    return "\n".join(linhas)


def main() -> int:
    args = parse_args()
    caminho = Path(args.trades)
    if not caminho.exists():
        print(f"[ERRO] Arquivo não encontrado: {caminho}", file=sys.stderr)
        return 1

    trades = ler_trades(caminho)
    trades_filtrados = [t for t in trades if t["min_score"] == args.min_score and t["ativo"].lower() == args.ativo.lower()]

    if not trades_filtrados:
        print(f"[AVISO] Nenhum trade para {args.ativo} min_score={args.min_score:.2f}", file=sys.stderr)

    rel = gerar_relatorio(trades_filtrados, args.ativo, args.min_score, args.ponto_real)

    if args.saida == "-":
        print(rel)
    else:
        Path(args.saida).write_text(rel, encoding="utf-8")
        print(f"Relatório salvo em: {args.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
