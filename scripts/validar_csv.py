#!/usr/bin/env python3
"""validar_csv.py — Valida e opcionalmente limpa um CSV M15 de candles.

Checa formato, datas inválidas, duplicatas, ordem, candles fora do grid de
15 minutos, fins de semana e candles degenerados (high < low ou close <= 0).

Uso:
  python scripts/validar_csv.py --csv data/WIN$N_M15.csv
  python scripts/validar_csv.py --csv data/WIN$N_M15.csv --corrigir --saida data/limpo.csv
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

FMT = "%Y-%m-%d %H:%M"


def _parse_row(row: dict[str, str]) -> tuple[dict | None, str | None]:
    def get(k: str) -> str:
        return (row.get(k) or row.get(k.lower()) or row.get(f"<{k.upper()}>") or "").strip()

    t_raw = (row.get("time") or row.get("Time")
             or f"{get('DATE')} {get('TIME')}").strip()
    try:
        dt = datetime.strptime(t_raw, FMT)
    except ValueError:
        return None, "data_invalida"
    if dt.weekday() >= 5:
        return {"_erro": "fim_de_semana", "time": t_raw}, "fim_de_semana"
    if dt.minute % 15 != 0:
        return {"_erro": "fora_grid_m15", "time": t_raw}, "fora_grid_m15"
    try:
        o, h, l, c = float(get("OPEN")), float(get("HIGH")), float(get("LOW")), float(get("CLOSE"))
        v = int(float(get("TICKVOL") or get("VOLUME") or 0))
    except ValueError:
        return None, "preco_invalido"
    if o <= 0 or c <= 0 or h < l or not (l <= o <= h) or not (l <= c <= h):
        return {"_erro": "ohlc_invalido", "time": t_raw}, "ohlc_invalido"
    return {"time": t_raw, "open": o, "high": h, "low": l, "close": c,
            "volume": v, "_dt": dt}, None


def validar(csv_path: Path) -> tuple[dict, list[dict]]:
    problemas: Counter[str] = Counter()
    validos: dict[str, dict] = {}
    vistos: Counter[str] = Counter()
    total = 0

    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            return {"erro": "CSV vazio/sem cabecalho"}, []
        for row in reader:
            total += 1
            item, erro = _parse_row(row)
            if erro:
                problemas[erro] += 1
                continue
            assert item is not None
            vistos[item["time"]] += 1
            validos[item["time"]] = item

    duplicatas = sum(1 for n in vistos.values() if n > 1)
    if duplicatas:
        problemas["duplicata"] = duplicatas
    ordenados = [item["time"] for item in validos.values()]
    if ordenados != sorted(ordenados):
        problemas["fora_de_ordem"] = sum(
            1 for a, b in zip(ordenados, ordenados[1:]) if b < a
        )

    relatorio = {
        "arquivo": str(csv_path),
        "total_linhas": total,
        "validos": len(validos),
        "problemas": dict(problemas),
        "periodo": (min(ordenados), max(ordenados)) if ordenados else (None, None),
    }
    limpos = [{k: v for k, v in validos[t].items() if k != "_dt"} for t in sorted(validos)]
    return relatorio, limpos


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Valida/limpa CSV M15")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--corrigir", action="store_true", help="Gera CSV limpo (dedup/ordem/filtro)")
    ap.add_argument("--saida", default=None, help="Arquivo de saída com --corrigir")
    args = ap.parse_args()

    path = Path(args.csv)
    if not path.exists():
        print(f"[ERRO] CSV não encontrado: {path}", file=sys.stderr)
        return 1
    rel, limpos = validar(path)
    print("=" * 60)
    print(f"Arquivo: {rel.get('arquivo')}")
    print(f"Linhas: {rel.get('total_linhas')} | válidos: {rel.get('validos')}")
    print(f"Período: {rel.get('periodo')}")
    print(f"Problemas: {rel.get('problemas') or 'nenhum'}")
    print("=" * 60)
    if args.corrigir:
        saida = Path(args.saida) if args.saida else path.with_name(path.stem + "_limpo.csv")
        saida.parent.mkdir(parents=True, exist_ok=True)
        with open(saida, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
            w.writeheader()
            for r in limpos:
                w.writerow({**r, "open": round(r["open"], 1), "high": round(r["high"], 1),
                            "low": round(r["low"], 1), "close": round(r["close"], 1)})
        print(f"[OK] CSV limpo salvo em: {saida} ({len(limpos)} candles)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
