from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_fiborange_dolar import (
    baixar_dolar_yahoo,
    carregar_csv_dolar,
    perfil_dolar_conservador,
    perfil_dolar_assertivo,
    run_agent_backtest,
)
import agent_fiborange_dolar as ad

BASE = Path(__file__).resolve().parent.parent
DATA_CSV = BASE / "data" / "_dl_dolar_yahoo.csv"

# ── Intervalo desejado ─────────────────────────────────────────────────────────
# Usuário pediu: "dia 30 ao 03/12" — interpretado como 30/12 a 03/01 (reveillon)
# (Se quiser outro intervalo, mude START / END abaixo.)
START = "2026-11-27"
END = "2026-12-03"

TIME_FMT = "%Y-%m-%d %H:%M"


def filtrar_por_data(rows: list[dict], start: str, end: str) -> list[dict]:
    d0 = datetime.strptime(start + " 00:00", TIME_FMT)
    d1 = datetime.strptime(end + " 23:59", TIME_FMT)
    out = []
    for r in rows:
        dt = datetime.strptime(r["time"], TIME_FMT)
        if d0 <= dt <= d1:
            out.append(r)
    return out


def executar_backtest(rows: list[dict], nome_perfil: str, cfg, label: str):
    """Executa o backtest sobre um conjunto de linhas CSV já filtrado."""
    # Grava CSV temporário
    tmp = BASE / "data" / "_tmp_dolar_filtered.csv"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        for r in rows:
            w.writerow(r)

    # Escala ×100.000
    scaled_rows = carregar_csv_dolar(str(tmp), scale=100_000)
    tmp_scaled = BASE / "data" / "_tmp_dolar_filtered_scaled.csv"
    with open(tmp_scaled, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        for r in scaled_rows:
            w.writerow({
                "time": r["time"],
                "open": round(r["open"], 1),
                "high": round(r["high"], 1),
                "low": round(r["low"], 1),
                "close": round(r["close"], 1),
                "volume": r["volume"],
            })

    import os
    os.environ["MOCK_DATA_CSV"] = str(tmp_scaled)
    try:
        trades, stats = run_agent_backtest(cfg, 0, 24)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)
        tmp.unlink(missing_ok=True)
        tmp_scaled.unlink(missing_ok=True)

    print(f"\n=== {label} ===")
    print(f"Perfil: {nome_perfil}")
    print(f"Trades: {len(trades)}")
    wins = sum(1 for t in trades if t.get("resultado") == "WIN")
    losses = sum(1 for t in trades if t.get("resultado") == "LOSS")
    be = len(trades) - wins - losses
    print(f"WIN: {wins} | LOSS: {losses} | BE: {be}")
    pts = stats.get("pontos_liquido", 0)
    print(f"Pontos líquidos: {pts:+.1f}  =>  R$ {pts * 0.20:+.2f}")
    print(f"Skips: {stats.get('skips', {})}")

    for t in trades:
        print(f"  {t['gatilho'][:10]} | {t['lado']:4} | entry {t['preco_entrada']:,.1f} -> exit {t['preco_saida']:,.1f} | {t['pontos']:+.1f} pts | R$ {t['brl']:+.2f} | {t['resultado']:4} | {t['motivo']}")


def main():
    rows_raw = carregar_csv_dolar(str(DATA_CSV), scale=1.0)
    print(f"CSV carregado: {len(rows_raw)} candles | {rows_raw[0]['time']} ate {rows_raw[-1]['time']}")

    rows_filt = filtrar_por_data(rows_raw, START, END)
    print(f"Filtrado {START} ate {END}: {len(rows_filt)} candles")

    if not rows_filt:
        print("Nenhum dado no intervalo informado.")
        return

    executar_backtest(rows_filt, "dolar_conservador", perfil_dolar_conservador(), "CONSERVADOR (stop R$ 50 / meta R$ 100)")
    executar_backtest(rows_filt, "dolar_assertivo", perfil_dolar_assertivo(), "ASSERTIVO (stop R$ 100 / meta R$ 200)")


if __name__ == "__main__":
    main()
