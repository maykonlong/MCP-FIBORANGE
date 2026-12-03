import csv
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange_dolar import (
    carregar_csv_dolar,
    perfil_dolar_conservador,
    run_agent_backtest,
)
from agent_fiborange import AgentConfig, TIME_FMT

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

def run_csv(csv_path, cfg, label, scale=100_000):
    """Carrega CSV, escala (se necessário), grava CSV temporário e roda backtest."""
    rows = carregar_csv_dolar(str(csv_path), scale=scale)
    tmp = DATA / f"_tmp_backtest_{label.replace(' ', '_').replace('(', '').replace(')', '').replace('/', '_')}.csv"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        for r in rows:
            w.writerow({
                "time": r["time"],
                "open": round(r["open"], 1),
                "high": round(r["high"], 1),
                "low": round(r["low"], 1),
                "close": round(r["close"], 1),
                "volume": r["volume"],
            })

    os.environ["MOCK_DATA_CSV"] = str(tmp)
    try:
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)
        tmp.unlink(missing_ok=True)

    print(f"\n=== {label} ===")
    print(f"CSV: {csv_path}")
    print(f"Trades: {len(trades)}")
    wins = sum(1 for t in trades if t.get("resultado") == "WIN")
    losses = sum(1 for t in trades if t.get("resultado") == "LOSS")
    be = len(trades) - wins - losses
    print(f"WIN: {wins} | LOSS: {losses} | BE: {be}")
    pts = stats.get("pontos_liquido", 0)
    print(f"Pontos líquidos: {pts:+.1f}  =>  R$ {pts * 0.20:+.2f}")
    print(f"Skips: {stats.get('skips', {})}")
    for t in trades:
        print(f"  {t['gatilho'][:10]} | {t['lado']:4} | {t['preco_entrada']:,.1f} -> {t['preco_saida']:,.1f} | {t['pontos']:+.1f} pts | R$ {t['brl']:+.2f} | {t['resultado']:4} | {t['motivo']}")


def main():
    # ── DÓLAR conservador (stop R$50, meta R$100, min_score=0.55) ──
    cfg_dolar = perfil_dolar_conservador()
    run_csv(DATA / "_10d_dolar.csv", cfg_dolar, "Dolar_conservador")

    # ── MINI ÍNDICE conservador (stop R$50, meta R$100, min_score=0.55) ──
    cfg_mi = AgentConfig()
    cfg_mi.lookback = 15
    cfg_mi.atr_min = 250.0
    cfg_mi.atr_max = 3000.0
    cfg_mi.min_score = 0.55
    cfg_mi.partial_at = 0.618
    cfg_mi.be_buffer = 0.382
    cfg_mi.trail_at = 0.8
    cfg_mi.trail_dist = 0.382
    cfg_mi.fib_alvo = 1.618
    cfg_mi.fib_alvo2 = 2.0
    cfg_mi.protetor_at = 0.3
    cfg_mi.protetor_saida = 0.1
    cfg_mi.stop_diario = 250.0   # R$ 50/dia
    cfg_mi.meta_diaria = 500.0   # R$ 100/dia
    cfg_mi.stop_semanal = 500.0  # R$ 100/semana
    run_csv(DATA / "WIN$N_M15.csv", cfg_mi, "MiniIndice_conservador")


if __name__ == "__main__":
    main()