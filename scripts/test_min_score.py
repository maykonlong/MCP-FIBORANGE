#!/usr/bin/env python3
"""test_min_score.py — compara min_score ∈ {0.55, 0.50, 0.45, 0.40} no IBOV/^BVSP M15.

Usa o CSV atual de data/WIN$N_M15.csv (ou IBOV_M15.csv) e o perfil conservador
documentado: stop_diario=250 pts (R$ 50), meta_diaria=500 pts (R$ 100), volume=1.

Saída: tabela comparativa com trades, wins/losses, R$ líquido, pior dia,
soma de perdas, drawdown máximo e maior sequência de dias negativos.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
CSV_PADRAO = DATA / "WIN$N_M15.csv"  # já contém ^BVSP (proxy) via baixar_dados_yahoo

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


def run_cfg(csv_path: str, min_score: float):
    os.environ["MOCK_DATA_CSV"] = str(csv_path)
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


def metrics(trades):
    daily = {}
    for t in trades:
        d = t["gatilho"][:10]
        daily.setdefault(d, 0.0)
        daily[d] += t["brl"]

    losses = [t for t in trades if t["resultado"] == "LOSS"]
    sum_loss_brl = sum(t["brl"] for t in losses)

    worst_day = min(daily.values()) if daily else 0.0
    best_day = max(daily.values()) if daily else 0.0

    # drawdown máximo (pico -> vale da curva acumulada, ordem cronológica)
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for d in sorted(daily):
        cum += daily[d]
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > max_dd:
            max_dd = dd

    # maior sequência de dias com perda (daily < 0)
    max_streak = 0
    cur = 0
    for d in sorted(daily):
        if daily[d] < 0:
            cur += 1
            if cur > max_streak:
                max_streak = cur
        else:
            cur = 0

    n_loss_days = sum(1 for v in daily.values() if v < 0)
    return {
        "n_trades": len(trades),
        "wins": sum(1 for t in trades if t["resultado"] == "WIN"),
        "losses": len(losses),
        "be": len(trades) - sum(1 for t in trades if t["resultado"] in ("WIN", "LOSS")),
        "brl_liq": sum(t["brl"] for t in trades),
        "worst_day": worst_day,
        "best_day": best_day,
        "sum_loss_brl": sum_loss_brl,
        "max_dd": max_dd,
        "max_streak": max_streak,
        "n_loss_days": n_loss_days,
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    csv_path = str(CSV_PADRAO)
    for ms in [0.55, 0.50, 0.45, 0.40]:
        trades, stats = run_cfg(csv_path, ms)
        m = metrics(trades)
        print("=" * 88)
        print(f"min_score={ms}")
        print("=" * 88)
        print(f"Trades: {m['n_trades']} | WIN: {m['wins']} | LOSS: {m['losses']} | BE: {m['be']}")
        print(f"R$ líquido total: {m['brl_liq']:+.2f}")
        print(f"Pior dia: {m['worst_day']:+.2f} | Melhor dia: {m['best_day']:+.2f}")
        print(f"Soma de perdas: {m['sum_loss_brl']:+.2f}")
        print(f"Max drawdown (pico→vale): {m['max_dd']:+.2f}")
        print(f"Maior sequência de dias negativos: {m['max_streak']}")
        print(f"Dias com perda: {m['n_loss_days']}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
