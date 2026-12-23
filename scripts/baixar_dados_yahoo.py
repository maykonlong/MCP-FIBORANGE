#!/usr/bin/env python3
"""
baixar_dados_yahoo.py — Baixa candles reais de 15 min do Ibovespa (^BVSP)
via API JSON do Yahoo Finance, usando APENAS a stdlib (sem numpy/pandas,
que são bloqueados pela política de Controle de Aplicativo desta máquina).

Como o WIN (mini índice) ≈ IBOV (base pequena), os pontos do ^BVSP servem
de proxy real para testar a lógica FIBORANGE. O CSV é salvo no formato que o
mock_fiborange_mcp._load_or_generate() já entende:

    time,open,high,low,close,volume

Uso:
  python baixar_dados_yahoo.py            # default: ^BVSP, 15m, 1 mês
  python baixar_dados_yahoo.py --range 2mo
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_CSV = BASE_DIR / "data" / "WIN$N_M15.csv"

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "application/json",
}
TZ_B3 = timezone(timedelta(hours=-3))   # B3: UTC-3 (sem horário de verão desde 2019)


def baixar(symbol: str, interval: str, rng: str) -> list[dict]:
    url = URL.format(symbol=urllib.request.quote(symbol, safe=""))
    full = f"{url}?interval={interval}&range={rng}&includePrePost=false"
    req = urllib.request.Request(full, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    result = data["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    candles: list[dict] = []
    for i, t in enumerate(ts):
        o, h, l, c, v = (q["open"][i], q["high"][i], q["low"][i],
                         q["close"][i], q["volume"][i])
        if o is None or h is None or l is None or c is None:
            continue
        dt = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(TZ_B3)
        # mantém só o pregão B3 (10:00–17:59)
        if not (10 <= dt.hour <= 17):
            continue
        candles.append({
            "time": dt.strftime("%Y-%m-%d %H:%M"),
            "open": round(o, 1),
            "high": round(h, 1),
            "low": round(l, 1),
            "close": round(c, 1),
            "volume": int(v or 0),
        })
    return candles


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    ap = argparse.ArgumentParser(description="Baixa candles 15m reais (Yahoo, stdlib)")
    ap.add_argument("--symbol", default="^BVSP")
    ap.add_argument("--interval", default="15m")
    ap.add_argument("--range", default="1mo")
    ap.add_argument("--saida", default=None,
                    help="CSV de destino (padrão: data/WIN$N_M15.csv)")
    args = ap.parse_args()

    print(f"Baixando {args.symbol} interval={args.interval} range={args.range} ...")
    candles = baixar(args.symbol, args.interval, args.range)
    if not candles:
        print("ERRO: nenhum candle recebido.")
        return 1

    destino = Path(args.saida) if args.saida else DATA_CSV
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        w.writerows(candles)

    print(f"[OK] {len(candles)} candles salvos em: {destino}")
    print(f"     {candles[0]['time']} -> {candles[-1]['time']}")
    print(f"     último fechamento: {candles[-1]['close']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
