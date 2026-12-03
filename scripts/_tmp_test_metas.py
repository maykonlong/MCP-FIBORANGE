import csv
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange_dolar import carregar_csv_dolar, perfil_dolar_conservador, run_agent_backtest
from agent_fiborange import AgentConfig, TIME_FMT

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"

META_TESTES = [500, 1000, 2500, 5000, 10000]  # pts = R$ 100, 200, 500, 1000, 2000

def run_backtest(csv_path, cfg, scale=100_000):
    rows = carregar_csv_dolar(str(csv_path), scale=scale)
    tmp = DATA / f"_tmp_bt_{os.path.basename(csv_path)}"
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
    return trades, stats

def make_cfg(meta_pts):
    cfg = perfil_dolar_conservador()
    cfg.min_score = 0.40     # mais permissivo -> gera LOSSs para testar stop/meta
    cfg.meta_diaria = float(meta_pts)
    cfg.stop_diario = 250.0  # R$ 50 fixo
    return cfg

def summarize(label, trades, stats):
    pts = stats.get("pontos_liquido", 0)
    brl = pts * 0.20
    wins = sum(1 for t in trades if t.get("resultado") == "WIN")
    losses = sum(1 for t in trades if t.get("resultado") == "LOSS")
    be = len(trades) - wins - losses
    # PnL por dia
    daily = {}
    for t in trades:
        day = t["gatilho"][:10]
        daily[day] = daily.get(day, 0) + t["brl"]
    max_day = max(daily.values()) if daily else 0
    min_day = min(daily.values()) if daily else 0
    return {
        "label": label,
        "trades": len(trades),
        "win": wins,
        "loss": losses,
        "be": be,
        "pts": pts,
        "brl": brl,
        "max_day_brl": max_day,
        "min_day_brl": min_day,
    }

def main():
    print("=" * 80)
    print("BACKTEST VARIANDO META DIÁRIA (stop fixo R$ 50 = 250 pts)")
    print("=" * 80)
    
    resultados_dolar = []
    resultados_mi = []
    
    for meta in META_TESTES:
        print(f"\n--- Meta R$ {meta/5:.0f} ({meta} pts) ---")
        
        # Dólar
        cfg = make_cfg(meta)
        trades_d, stats_d = run_backtest(DATA / "_10d_dolar.csv", cfg, scale=100_000)
        r_d = summarize(f"R$ {meta/5:.0f}", trades_d, stats_d)
        resultados_dolar.append(r_d)
        
        # Mini Índice
        cfg_mi = AgentConfig()
        cfg_mi.lookback = 15
        cfg_mi.atr_min = 250.0
        cfg_mi.atr_max = 3000.0
        cfg_mi.min_score = 0.40
        cfg_mi.partial_at = 0.618
        cfg_mi.be_buffer = 0.382
        cfg_mi.trail_at = 0.8
        cfg_mi.trail_dist = 0.382
        cfg_mi.fib_alvo = 1.618
        cfg_mi.fib_alvo2 = 2.0
        cfg_mi.protetor_at = 0.3
        cfg_mi.protetor_saida = 0.1
        cfg_mi.stop_diario = 250.0
        cfg_mi.meta_diaria = float(meta)
        cfg_mi.stop_semanal = 500.0
        
        trades_mi, stats_mi = run_backtest(DATA / "WIN$N_M15.csv", cfg_mi, scale=1)
        r_mi = summarize(f"R$ {meta/5:.0f}", trades_mi, stats_mi)
        resultados_mi.append(r_mi)
    
    # Tabela comparativa
    print("\n" + "=" * 100)
    print("RESULTADO DÓLAR (BRL=X ×100k)")
    print("=" * 100)
    print(f"{'Meta':>8} | {'Trades':>6} | {'WIN':>4} | {'LOSS':>4} | {'Pts':>10} | {'R$':>12} | {'Max dia':>10} | {'Min dia':>10}")
    print("-" * 100)
    for r in resultados_dolar:
        print(f"{r['label']:>8} | {r['trades']:>6} | {r['win']:>4} | {r['loss']:>4} | {r['pts']:>10.1f} | {r['brl']:>12.2f} | {r['max_day_brl']:>10.2f} | {r['min_day_brl']:>10.2f}")
    
    print("\n" + "=" * 100)
    print("RESULTADO MINI ÍNDICE (^BVSP / WIN$N)")
    print("=" * 100)
    print(f"{'Meta':>8} | {'Trades':>6} | {'WIN':>4} | {'LOSS':>4} | {'Pts':>10} | {'R$':>12} | {'Max dia':>10} | {'Min dia':>10}")
    print("-" * 100)
    for r in resultados_mi:
        print(f"{r['label']:>8} | {r['trades']:>6} | {r['win']:>4} | {r['loss']:>4} | {r['pts']:>10.1f} | {r['brl']:>12.2f} | {r['max_day_brl']:>10.2f} | {r['min_day_brl']:>10.2f}")

if __name__ == "__main__":
    main()