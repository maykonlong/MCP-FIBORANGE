#!/usr/bin/env python3
"""Quadro dos ultimos 20 dias uteis para min_score 0.55, 0.50 e 0.45.

Dias uteis = datas distintas presentes em data/WIN$N_M15.csv (ultimas 20).
Inclui dias sem trade (0). Saida: um .txt por min_score em logs/ + resumo no console.
Perfil conservador: stop_diario=250 pts (R$50), meta_diaria=500 pts (R$100), volume=1.
"""
from __future__ import annotations
import csv, os, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
DATA = BASE / "data"
LOGS = BASE / "logs"
WIN_CSV = DATA / "WIN$N_M15.csv"  # o $ exige aspas simples no PowerShell p/ caminhos em linha de comando

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


def datas_uteis():
    with open(WIN_CSV, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    dias = sorted({r["time"][:10] for r in rows})
    return dias[-20:], rows[0]["time"], rows[-1]["time"]


def run_cfg(min_score: float):
    os.environ["MOCK_DATA_CSV"] = str(WIN_CSV)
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


def quadro(min_score, trades, dias20):
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["gatilho"][:10]].append(t)
    lines = []
    lines.append("=" * 78)
    lines.append(f"ULTIMOS 20 DIAS UTEIS - min_score={min_score:.2f} (conservador, vol=1, stop R$50, meta R$100)")
    lines.append("=" * 78)
    lines.append(f"{'Data':12s} | {'Trades':>6s} | {'WIN':>4s} | {'LOSS':>4s} | {'BE':>3s} | {'Pts':>9s} | {'R$':>10s} | Resultado")
    lines.append("-" * 78)
    tot_n = tot_w = tot_l = tot_be = 0
    tot_pts = 0.0
    daily_brl = {}
    for day in dias20:
        tl = by_day.get(day, [])
        # so conta trades dentro da janela de 20 dias
        w = sum(1 for t in tl if t["resultado"] == "WIN")
        l = sum(1 for t in tl if t["resultado"] == "LOSS")
        be = len(tl) - w - l
        pts = sum(t["pontos"] for t in tl)
        daily_brl[day] = pts * 0.20
        tot_n += len(tl); tot_w += w; tot_l += l; tot_be += be; tot_pts += pts
        res = "WIN" if pts > 0 else "LOSS" if pts < 0 else ("BE" if tl else "SEM TRADE")
        lines.append(f"{day:12s} | {len(tl):>6d} | {w:>4d} | {l:>4d} | {be:>3d} | {pts:>+9.1f} | {pts*0.20:>+10.2f} | {res}")
    lines.append("-" * 78)
    lines.append(f"{'TOTAL (20d)':12s} | {tot_n:>6d} | {tot_w:>4d} | {tot_l:>4d} | {tot_be:>3d} | {tot_pts:>+9.1f} | {tot_pts*0.20:>+10.2f} |")
    # estatisticas de perda na janela
    vals = list(daily_brl.values())
    dias_perda = sum(1 for v in vals if v < 0)
    soma_perdas = sum(v for v in vals if v < 0)
    cum = peak = max_dd = 0.0
    for d in dias20:
        cum += daily_brl[d]
        peak = max(peak, cum)
        max_dd = max(max_dd, peak - cum)
    streak = cur = 0
    for d in dias20:
        cur = cur + 1 if daily_brl[d] < 0 else 0
        streak = max(streak, cur)
    lines.append("")
    lines.append(f"Pior dia: {min(vals):+.2f} | Melhor dia: {max(vals):+.2f}")
    lines.append(f"Soma das perdas (dias negativos): {soma_perdas:+.2f} em {dias_perda} dia(s)")
    lines.append(f"Max drawdown (pico->vale): {max_dd:.2f} | Maior sequencia de dias negativos: {streak}")
    lines.append(f"Dias com trade: {sum(1 for d in dias20 if by_day.get(d))} | Dias sem trade: {sum(1 for d in dias20 if not by_day.get(d))}")
    lines.append("")
    lines.append("Detalhe dos trades na janela:")
    for day in dias20:
        for t in by_day.get(day, []):
            lines.append(f"  {t['gatilho']} {t['lado']:<4s} in {t['preco_entrada']:.1f} out {t['preco_saida']:.1f} | {t['pontos']:+.1f} pts | R$ {t['brl']:+.2f} | {t['motivo']:<8s} | {t['resultado']}")
    lines.append("=" * 78)
    return "\n".join(lines), tot_pts * 0.20, tot_n, tot_w, tot_l


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try: s.reconfigure(encoding="utf-8", errors="replace")
            except Exception: pass
    if not WIN_CSV.exists():
        print(f"ERRO: nao existe {WIN_CSV}"); return 1
    dias20, ini, fim = datas_uteis()
    print(f"CSV: {WIN_CSV.name} | candles {ini} -> {fim}")
    print(f"20 dias uteis: {dias20[0]} -> {dias20[-1]}")
    LOGS.mkdir(parents=True, exist_ok=True)
    for ms in (0.55, 0.50, 0.45):
        trades, stats = run_cfg(ms)
        texto, brl, n, w, l = quadro(ms, trades, dias20)
        out = LOGS / f"quadro20_min{ms:.2f}.txt"
        out.write_text(texto, encoding="utf-8")
        print(f"min_score={ms:.2f}: {n} trades | WIN {w} | LOSS {l} | R$ {brl:+.2f} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
