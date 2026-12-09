#!/usr/bin/env python3
"""
tradingview_csv.py — Importador/Normalizador de CSV exportado do TradingView
============================================================================

Normaliza CSVs do TradingView (formatos varios comuns) para o padrao do projeto:
    time,open,high,low,close,volume

Exemplos de formatos suportados (deteccion automatica):
  A) Date,Time,Open,High,Low,Close,Volume
  B) <DATE>,<TIME>,<OPEN>,<HIGH>,<LOW>,<CLOSE>,<VOL>
  C) time,open,high,low,close,volume
  D) data/hora ISO 8601

Filtro de sessao B3 (09:00-17:55) opcional (--no-filter para desativar).
"""

from __future__ import annotations

import argparse
import csv
import glob
import sys
from datetime import datetime, time as dtime, timezone, timedelta
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
TZ_B3 = timezone(timedelta(hours=-3))
B3_OPEN = dtime(9, 0)
B3_CLOSE = dtime(17, 55)


def _normalize_header(h: str) -> str:
    h = h.strip().lower()
    h = h.replace("<", "").replace(">", "")
    h = h.replace(" ", "_").replace("-", "_")
    return h


def _detect_delimiter(sample: str) -> str:
    for delim in [",", ";", "\t", "|"]:
        if sample.count(delim) > 2:
            return delim
    return ","


def _parse_datetime(date_str: str, time_str: Optional[str] = None) -> Optional[datetime]:
    combined = date_str.strip()
    if time_str:
        combined = f"{date_str.strip()} {time_str.strip()}"
    formats = [
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M%z", "%Y-%m-%dT%H:%M",
        "%Y%m%d %H%M%S", "%Y%m%d %H%M", "%Y%m%d%H%M%S", "%Y%m%d%H%M",
        "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(combined, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ_B3)
            else:
                dt = dt.astimezone(TZ_B3)
            return dt
        except ValueError:
            continue
    if time_str:
        for d_fmt in ["%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%m/%d/%Y"]:
            for t_fmt in ["%H:%M:%S", "%H:%M", "%H%M%S", "%H%M"]:
                try:
                    dt = datetime.strptime(f"{date_str.strip()} {time_str.strip()}", f"{d_fmt} {t_fmt}")
                    return dt.replace(tzinfo=TZ_B3)
                except ValueError:
                    continue
    return None


def _is_b3_session(dt: datetime) -> bool:
    t = dt.timetz()
    return B3_OPEN <= t < B3_CLOSE


def normalize_tradingview_csv(
    input_path: Path,
    output_path: Path,
    filter_b3_session: bool = True,
    symbol: str = "",
) -> tuple[int, int]:
    """Le CSV do TradingView, normaliza e salva. Retorna (lidas, gravadas)."""
    if not input_path.exists():
        raise FileNotFoundError(f"Arquivo nao encontrado: {input_path}")

    with open(input_path, "r", encoding="utf-8-sig") as f:
        sample = "".join(f.readline() for _ in range(5))
    delimiter = _detect_delimiter(sample)
    with open(input_path, "r", encoding="utf-8-sig") as f:
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except Exception:
            pass

    rows = []
    with open(input_path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter=delimiter)
        for row in reader:
            if row and any(cell.strip() for cell in row):
                rows.append(row)
    if not rows:
        raise ValueError("CSV vazio ou invalido")

    header_idx = 0
    header_norm = []
    known = {"date", "time", "open", "high", "low", "close", "volume",
             "timestamp", "datetime", "vol"}
    for i, row in enumerate(rows):
        norm = [_normalize_header(c) for c in row]
        matches = sum(1 for h in norm if h in known)
        if matches >= 4:
            header_idx = i
            header_norm = norm
            break
    if header_idx > 0:
        rows = rows[header_idx:]

    col_map = {}
    for i, h in enumerate(header_norm):
        if h in ("date",):
            col_map["date"] = i
        elif h in ("time",):
            col_map["time"] = i
        elif h in ("open",):
            col_map["open"] = i
        elif h in ("high",):
            col_map["high"] = i
        elif h in ("low",):
            col_map["low"] = i
        elif h in ("close",):
            col_map["close"] = i
        elif h in ("volume", "vol"):
            col_map["volume"] = i
        elif h in ("timestamp", "datetime"):
            if "date" not in col_map and "time" not in col_map:
                col_map["datetime"] = i

    for r in ["open", "high", "low", "close"]:
        if r not in col_map:
            raise ValueError(f"Coluna obrigatoria '{r}' nao encontrada. Header: {header_norm}")

    out_rows = []
    errors = 0
    for row in rows[1:]:
        try:
            dt = None
            if "datetime" in col_map:
                dt = _parse_datetime(row[col_map["datetime"]])
            elif "date" in col_map and "time" in col_map:
                dt = _parse_datetime(row[col_map["date"]], row[col_map["time"]])
            elif "date" in col_map:
                dt = _parse_datetime(row[col_map["date"]])
            elif "time" in col_map:
                dt = _parse_datetime(datetime.now().strftime("%Y-%m-%d"), row[col_map["time"]])
            if dt is None:
                errors += 1
                continue
            if filter_b3_session and not _is_b3_session(dt):
                continue
            o = float(row[col_map["open"]].replace(",", "."))
            h = float(row[col_map["high"]].replace(",", "."))
            l = float(row[col_map["low"]].replace(",", "."))
            c = float(row[col_map["close"]].replace(",", "."))
            v = 0
            if "volume" in col_map and col_map["volume"] < len(row):
                try:
                    v = int(float(row[col_map["volume"]].replace(",", ".")))
                except ValueError:
                    v = 0
            if not (o > 0 and h > 0 and l > 0 and c > 0):
                errors += 1
                continue
            if h < max(o, c) or l > min(o, c):
                errors += 1
                continue
            out_rows.append({
                "time": dt.strftime("%Y-%m-%d %H:%M"),
                "open": round(o, 1), "high": round(h, 1),
                "low": round(l, 1), "close": round(c, 1), "volume": v,
            })
        except Exception:
            errors += 1
            continue

    if not out_rows:
        raise ValueError("Nenhuma linha valida apos normalizacao")

    out_rows.sort(key=lambda x: x["time"])
    dedup = []
    seen = set()
    for r in out_rows:
        if r["time"] not in seen:
            seen.add(r["time"])
            dedup.append(r)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        writer.writerows(dedup)
    return len(rows) - 1, len(dedup)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Normaliza CSV do TradingView para o formato padrao do projeto.")
    ap.add_argument("-i", "--input", required=True, help="CSV de entrada (ou glob para --batch)")
    ap.add_argument("-o", "--output", required=True, help="CSV de saida (ou diretorio para --batch)")
    ap.add_argument("--symbol", default="", help="Simbolo (log)")
    ap.add_argument("--no-filter", action="store_true", help="Nao filtrar sessao B3")
    ap.add_argument("--batch", action="store_true", help="Processar glob de arquivos")
    args = ap.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if args.batch:
        output_path.mkdir(parents=True, exist_ok=True)
        files = glob.glob(str(input_path))
        if not files:
            print(f"Nenhum arquivo: {input_path}")
            return 1
        t_in = t_out = 0
        for fpath in files:
            src = Path(fpath)
            name = src.name.replace("_TV", "_M15").replace("_tv", "_M15")
            dst = output_path / name
            if dst.suffix.lower() != ".csv":
                dst = dst.with_suffix(".csv")
            try:
                nin, nout = normalize_tradingview_csv(src, dst, not args.no_filter, args.symbol)
                print(f"  {src.name} -> {dst.name}: {nin} lidas, {nout} gravadas")
                t_in += nin
                t_out += nout
            except Exception as exc:
                print(f"  ERRO {src.name}: {exc}")
        print(f"Total: {t_in} lidas, {t_out} gravadas")
        return 0

    try:
        nin, nout = normalize_tradingview_csv(input_path, output_path, not args.no_filter, args.symbol)
        print(f"[OK] {nin} linhas lidas, {nout} normalizadas -> {output_path}")
        return 0
    except Exception as exc:
        print(f"[ERRO] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
