#!/usr/bin/env python3
"""walk_forward.py — Validação out-of-sample simples (walk-forward cronológico).

Divide o CSV em treino (primeira fração) e teste (restante), escolhe o
min_score com melhor R$ líquido no treino e reporta o resultado no teste.
Usa o perfil base (padrão equilibrado_50) com backtest conservador.

Uso:
  python scripts/walk_forward.py --csv data/WIN$N_M15.csv --treino-pct 60
  python scripts/walk_forward.py --min-scores 0.45,0.50,0.55
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
CSV_PADRAO = BASE / "data" / "WIN$N_M15.csv"
sys.path.insert(0, str(HERE))
from agent_fiborange import perfil, run_agent_backtest  # noqa: E402


def _ler(csv_path: Path) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _escrever(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        w.writerows({k: r[k] for k in ["time", "open", "high", "low", "close", "volume"]}
                    for r in rows)


def _rodar(csv_path: Path, perfil_nome: str, min_score: float,
           intrabar: str = "cons") -> tuple[list[dict], dict]:
    cfg = perfil(perfil_nome)
    cfg.min_score = min_score
    cfg.intrabar_modo = intrabar
    os.environ["MOCK_DATA_CSV"] = str(csv_path)
    try:
        return run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)


def _resumo(trades: list[dict], stats: dict) -> str:
    pf = stats.get("profit_factor")
    pf_txt = "∞" if pf is None and trades else (f"{pf:.2f}" if pf is not None else "-")
    return (f"trades={len(trades):>3} W/L={stats.get('wins',0)}/{stats.get('losses',0)} "
            f"pts={stats.get('pontos_liquido',0):+.1f} "
            f"R$={stats.get('brl_liquido',0):+.2f} "
            f"PF={pf_txt} expR={stats.get('expectancy_R',0):+.2f}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Walk-forward out-of-sample FIBORANGE")
    ap.add_argument("--csv", default=str(CSV_PADRAO))
    ap.add_argument("--perfil", default="equilibrado_50")
    ap.add_argument("--treino-pct", type=float, default=60.0)
    ap.add_argument("--min-scores", default="0.45,0.50,0.55")
    ap.add_argument("--intrabar", choices=["cons", "cor", "m5", "m1"], default="cons",
                    help="Ordem dos eventos no candle (padrão: cons)")
    ap.add_argument("--otimista", action="store_true",
                    help="Usa intrabar otimista (padrão: conservador)")
    args = ap.parse_args()

    csv_path = Path(args.csv)
    if not csv_path.exists():
        print(f"[ERRO] CSV não encontrado: {csv_path}", file=sys.stderr)
        return 1
    rows = _ler(csv_path)
    if len(rows) < 50:
        print("[ERRO] CSV pequeno demais para walk-forward", file=sys.stderr)
        return 1
    corte = max(30, min(len(rows) - 30, int(len(rows) * args.treino_pct / 100.0)))
    train, test = rows[:corte], rows[corte:]
    scores = [float(x) for x in args.min_scores.split(",") if x.strip()]

    with tempfile.TemporaryDirectory() as td:
        p_train, p_test = Path(td) / "train.csv", Path(td) / "test.csv"
        _escrever(p_train, train)
        _escrever(p_test, test)
        print("=" * 78)
        print(f"WALK-FORWARD | perfil={args.perfil} | treino={len(train)} candles "
              f"({train[0]['time']} -> {train[-1]['time']})")
        print(f"TESTE: {len(test)} candles ({test[0]['time']} -> {test[-1]['time']})")
        print("=" * 78)
        best_ms, best_brl = scores[0], None
        for ms in scores:
            cfg = perfil(args.perfil)
            cfg.min_score = ms
            cfg.intrabar_modo = args.intrabar
            if args.otimista:
                cfg.intrabar_conservador = False
            os.environ["MOCK_DATA_CSV"] = str(p_train)
            try:
                tr, st = run_agent_backtest(cfg, 0, 24)
            finally:
                os.environ.pop("MOCK_DATA_CSV", None)
            brl = st.get("brl_liquido", 0.0)
            print(f"[TREINO] min_score={ms:.2f} | {_resumo(tr, st)}")
            if best_brl is None or brl > best_brl:
                best_ms, best_brl = ms, brl

        print("-" * 78)
        print(f"Escolhido no treino por R$: min_score={best_ms:.2f} (R$ {best_brl:+.2f})")
        print("-" * 78)
        for ms in scores:
            tr, st = _rodar(p_test, args.perfil, ms, args.intrabar)
            marca = " <= escolhido" if ms == best_ms else ""
            print(f"[TESTE ] min_score={ms:.2f} | {_resumo(tr, st)}{marca}")
        cfg = perfil(args.perfil)
        cfg.min_score = best_ms
        cfg.intrabar_modo = args.intrabar
        if args.otimista:
            cfg.intrabar_conservador = False
        os.environ["MOCK_DATA_CSV"] = str(p_test)
        try:
            _, st = run_agent_backtest(cfg, 0, 24)
        finally:
            os.environ.pop("MOCK_DATA_CSV", None)
        print("=" * 78)
        print(f"RESULTADO OUT-OF-SAMPLE (escolhido): R$ {st.get('brl_liquido',0):+.2f} "
              f"| PF={st.get('profit_factor')} | expectancy_R={st.get('expectancy_R')}")
        print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
