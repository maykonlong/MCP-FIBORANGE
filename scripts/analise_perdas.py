#!/usr/bin/env python3
"""Análise detalhada de perdas para diferentes min_score no IBOV_M15.csv (60 dias)."""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
IBOV_CSV = DATA / "IBOV_M15.csv"

sys.path.insert(0, str(HERE))
from agent_fiborange import AgentConfig, run_agent_backtest  # noqa: E402


def run_cfg(min_score: float, label: str):
    os.environ["MOCK_DATA_CSV"] = str(IBOV_CSV)
    try:
        cfg = AgentConfig()
        cfg.min_score = min_score
        cfg.stop_diario = 250.0
        cfg.meta_diaria = 500.0
        cfg.volume = 1
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)

    # --- Métricas de perda ---
    losses = [t for t in trades if t["resultado"] == "LOSS"]
    daily = {}
    for t in trades:
        d = t["gatilho"][:10]
        daily.setdefault(d, 0.0)
        daily[d] += t["brl"]

    # pior dia
    worst_day = min(daily.values()) if daily else 0.0
    worst_day_date = min(daily, key=daily.get) if daily else ""

    # soma de todas as perdas (bruto, sem ganhos)
    sum_loss_brl = sum(t["brl"] for t in losses)

    # drawdown máximo (pico -> vale da curva acumulada)
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    max_dd_peak = max_dd_valley = ""
    for d in sorted(daily):
        cum += daily[d]
        if cum > peak:
            peak = cum
            max_dd_peak = d
        dd = peak - cum
        if dd > max_dd:
            max_dd = dd
            max_dd_valley = d

    # maior sequência de dias com perda
    max_streak = 0
    current = 0
    for d in sorted(daily):
        if daily[d] < 0:
            current += 1
            max_streak = max(max_streak, current)
        else:
            current = 0

    # maiores trades perdedores individuais
    top_losses = sorted(losses, key=lambda t: t["brl"])[:5]

    print(f"\n{'='*70}")
    print(f"CENÁRIO: {label}  (min_score={min_score})")
    print(f"{'='*70}")
    print(f"Total trades: {len(trades)} | WIN: {sum(1 for t in trades if t['resultado']=='WIN')} | LOSS: {len(losses)}")
    print(f"R$ líquido total: {stats['brl_liquido']:+.2f}")
    print(f"\n--- PERDAS ---")
    print(f"Pior dia: {worst_day:+.2f} ({worst_day_date})")
    print(f"Soma de todos os prejuízos (bruto): {sum_loss_brl:+.2f}")
    print(f"Max drawdown (pico→vale): {max_dd:+.2f} (pico {max_dd_peak} -> vale {max_dd_valley})")
    print(f"Maior sequência de dias negativos: {max_streak}")
    print(f"Dias com prejuízo: {sum(1 for v in daily.values() if v < 0)} / {len(daily)}")

    if top_losses:
        print(f"\nTop {len(top_losses)} maiores trades perdedores:")
        for t in top_losses:
            print(f"  {t['gatilho']} {t['lado']} {t['pontos']:+.1f} pts = {t['brl']:+.2f} R$ | {t['motivo']}")
    else:
        print("\nNenhum trade perdedor (0 LOSS).")

    return {
        "label": label,
        "min_score": min_score,
        "trades": len(trades),
        "wins": sum(1 for t in trades if t["resultado"] == "WIN"),
        "losses": len(losses),
        "brl_liq": stats["brl_liquido"],
        "worst_day": worst_day,
        "sum_loss_brl": sum_loss_brl,
        "max_dd": max_dd,
        "max_streak": max_streak,
    }


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    results = []
    results.append(run_cfg(0.55, "Conservador DOCUMENTADO"))
    results.append(run_cfg(0.45, "Conservador PADRÃO (agent_fiborange.py default)"))
    results.append(run_cfg(0.40, "Teste _tmp_test_metas.py"))

    # Tabela comparativa
    print(f"\n{'='*70}")
    print("COMPARATIVO RESUMIDO")
    print(f"{'='*70}")
    print(f"{'Cenário':35s} | {'Trades':>6} | {'WIN':>4} | {'LOSS':>4} | {'R$ Liq':>10} | {'Pior Dia':>10} | {'Soma Loss':>11} | {'Max DD':>10} | {'Streak':>6}")
    print("-" * 100)
    for r in results:
        print(f"{r['label']:35s} | {r['trades']:>6} | {r['wins']:>4} | {r['losses']:>4} | {r['brl_liq']:>+10.2f} | {r['worst_day']:>+10.2f} | {r['sum_loss_brl']:>+11.2f} | {r['max_dd']:>+10.2f} | {r['max_streak']:>6}")

    return 0


if __name__ == "__main__":
    sys.exit(main())