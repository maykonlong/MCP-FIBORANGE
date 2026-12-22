#!/usr/bin/env python3
"""atualizar_eventos.py — Gera/atualiza config/eventos_alto_impacto.json.

Ordem de provedores (--provedor auto):
  1. Trading Economics (TRADING_ECONOMICS_KEY)
  2. Finnhub (FINNHUB_KEY)
  3. FMP (FMP_API_KEY)
  4. Regras aproximadas (sem chave; payroll/FOMC/CPI/IPCA) — marcadas como "aprox"

As chaves são lidas de variáveis de ambiente e nunca são gravadas em log.
Também gera config/feriados_b3.json com feriados nacionais + dias sem pregão B3.

Uso:
  python scripts/atualizar_eventos.py --dias 30
  python scripts/atualizar_eventos.py --de 2026-12-22 --ate 2027-03-31
  python scripts/atualizar_eventos.py --de 2026-01-01 --ate 2027-12-31 --provedor regras --feriados
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
EVENTOS_JSON = BASE_DIR / "config" / "eventos_alto_impacto.json"
FERIADOS_JSON = BASE_DIR / "config" / "feriados_b3.json"
TZ_B3 = timezone(timedelta(hours=-3))
TZ_ET = timezone(timedelta(hours=-5))

PAISES_BR_US = {"brazil", "brasil", "br", "united states", "united states of america", "usa", "us"}

# Reuniões do FOMC em 2026 (dia da decisão; 14:00 ET). Fonte: calendário Federal Reserve.
FOMC_2026 = [
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17",
    "2026-07-29", "2026-09-16", "2026-10-28", "2026-12-09",
]


def _get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "MCP-FIBORANGE/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _parse_to_b3(s: str) -> datetime | None:
    if not s:
        return None
    txt = str(s).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(txt, fmt)
            dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(TZ_B3).replace(tzinfo=None)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(txt)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TZ_B3).replace(tzinfo=None)
    except ValueError:
        return None


def _evento(dt: datetime, label: str, aprox: bool = False) -> dict:
    fim = dt + timedelta(minutes=15)
    ev = {
        "data": dt.strftime("%Y-%m-%d"),
        "inicio": dt.strftime("%H:%M"),
        "fim": fim.strftime("%H:%M") if fim.date() == dt.date() else "23:59",
        "label": label,
    }
    if aprox:
        ev["aprox"] = True
    return ev


def _us_dst(dt: datetime) -> bool:
    """Aproxima horário de verão dos EUA (2º dom mar → 1º dom nov)."""
    y = dt.year
    mar = date(y, 3, 1)
    start = mar + timedelta(days=(6 - mar.weekday()) % 7 + 7)
    nov = date(y, 11, 1)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7)
    return datetime(y, 3, start.day, 2) <= dt < datetime(y, 11, end.day, 2)


def _et_to_b3(dt_et: datetime) -> datetime:
    offset = -4 if _us_dst(dt_et) else -5
    aware = dt_et.replace(tzinfo=timezone(timedelta(hours=offset)))
    return aware.astimezone(TZ_B3).replace(tzinfo=None)


def _filtrar(eventos: list[dict], de: date, ate: date) -> list[dict]:
    out = []
    for ev in eventos:
        try:
            d = date.fromisoformat(ev["data"])
        except (ValueError, KeyError):
            continue
        if de <= d <= ate:
            out.append(ev)
    return out


def _dedupe(eventos: list[dict]) -> list[dict]:
    seen: set[tuple[str, str, str]] = set()
    out = []
    for ev in sorted(eventos, key=lambda e: (e["data"], e["inicio"], e["label"])):
        key = (ev["data"], ev["inicio"], ev["label"].lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out


def buscar_tradingeconomics(de: date, ate: date) -> list[dict]:
    key = (os.environ.get("TRADING_ECONOMICS_KEY") or "").strip()
    if not key:
        return []
    q = urllib.parse.urlencode({"c": key, "d1": de.isoformat(), "d2": ate.isoformat(), "f": "json"})
    data = _get_json(f"https://api.tradingeconomics.com/calendar?{q}")
    out = []
    for row in data or []:
        try:
            if str(row.get("Country", "")).strip().lower() not in PAISES_BR_US:
                continue
            if int(row.get("Importance", 0) or 0) < 3:
                continue
        except (TypeError, ValueError):
            continue
        dt = _parse_to_b3(str(row.get("Date", "")))
        if not dt:
            continue
        label = f"{row.get('Event') or row.get('Category') or 'Evento'} ({row.get('Country')})"
        out.append(_evento(dt, label))
    return _filtrar(out, de, ate)


def buscar_finnhub(de: date, ate: date) -> list[dict]:
    key = (os.environ.get("FINNHUB_KEY") or os.environ.get("FINNHUB_API_KEY") or "").strip()
    if not key:
        return []
    q = urllib.parse.urlencode({"from": de.isoformat(), "to": ate.isoformat(), "token": key})
    data = _get_json(f"https://finnhub.io/api/v1/calendar/economic?{q}")
    out = []
    for row in (data or {}).get("economicCalendar", []):
        if str(row.get("country", "")).strip().lower() not in PAISES_BR_US:
            continue
        if str(row.get("impact", "")).strip().lower() != "high":
            continue
        dt = _parse_to_b3(str(row.get("time", "")))
        if not dt:
            continue
        out.append(_evento(dt, f"{row.get('event') or 'Evento'} ({row.get('country')})"))
    return _filtrar(out, de, ate)


def buscar_fmp(de: date, ate: date) -> list[dict]:
    key = (os.environ.get("FMP_API_KEY") or "").strip()
    if not key:
        return []
    q = urllib.parse.urlencode({"from": de.isoformat(), "to": ate.isoformat(), "apikey": key})
    data = _get_json(f"https://financialmodelingprep.com/api/v3/economic_calendar?{q}")
    out = []
    for row in data or []:
        if str(row.get("country", "")).strip().lower() not in PAISES_BR_US:
            continue
        if str(row.get("impact", "")).strip().lower() != "high":
            continue
        dt = _parse_to_b3(str(row.get("date", "")))
        if not dt:
            continue
        out.append(_evento(dt, f"{row.get('event') or 'Evento'} ({row.get('country')})"))
    return _filtrar(out, de, ate)


def _primeira_sexta(ano: int, mes: int) -> date:
    d = date(ano, mes, 1)
    return d + timedelta(days=(4 - d.weekday()) % 7)


def _dia_ajustado(ano: int, mes: int, dia: int) -> date:
    d = date(ano, mes, min(dia, 28))
    if d.weekday() >= 5:
        d += timedelta(days=7 - d.weekday())
    return d


def _meses(de: date, ate: date):
    y, m = de.year, de.month
    while date(y, m, 1) <= ate:
        yield y, m
        m += 1
        if m > 12:
            m, y = 1, y + 1


def buscar_regras(de: date, ate: date) -> list[dict]:
    """Fallback aproximado (sem chave): payroll, FOMC, CPI EUA e IPCA."""
    out: list[dict] = []
    fomc = {date.fromisoformat(d) for d in FOMC_2026}
    for y, m in _meses(de, ate):
        # Payroll EUA: 1ª sexta-feira, 08:30 ET
        d = _primeira_sexta(y, m)
        out.append(_evento(_et_to_b3(datetime(y, m, d.day, 8, 30)),
                           "Payroll EUA (aprox)", aprox=True))
        # CPI EUA: ~dia 12, 08:30 ET
        d = _dia_ajustado(y, m, 12)
        out.append(_evento(_et_to_b3(datetime(y, m, d.day, 8, 30)),
                           "CPI EUA (aprox)", aprox=True))
        # IPCA: ~dia 10, 09:00 BRT
        d = _dia_ajustado(y, m, 10)
        out.append(_evento(datetime(y, m, d.day, 9, 0),
                           "IPCA (aprox)", aprox=True))
    for d in sorted(fomc):
        out.append(_evento(_et_to_b3(datetime(d.year, d.month, d.day, 14, 0)),
                           "FOMC decisão (aprox)", aprox=True))
    return _filtrar(_dedupe(out), de, ate)


def _pascoa(ano: int) -> date:
    """Algoritmo de Meeus/Jones/Butcher (Gregoriano)."""
    a = ano % 19
    b = ano // 100
    c = ano % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(ano, mes, dia)


def feriados_b3(anos: list[int]) -> list[dict]:
    fixos = [(1, 1, "Confraternização Universal"), (4, 21, "Tiradentes"),
             (5, 1, "Dia do Trabalho"), (9, 7, "Independência"),
             (10, 12, "Nossa Senhora Aparecida"), (11, 2, "Finados"),
             (11, 15, "Proclamação da República"), (11, 20, "Consciência Negra"),
             (12, 25, "Natal")]
    out: list[dict] = []
    for y in sorted(set(anos)):
        for m, d, nome in fixos:
            out.append({"data": date(y, m, d).isoformat(), "feriado": nome})
        p = _pascoa(y)
        for delta, nome in [(-48, "Carnaval (segunda)"), (-47, "Carnaval (terça)"),
                            (-2, "Sexta-feira da Paixão"), (60, "Corpus Christi")]:
            out.append({"data": (p + timedelta(days=delta)).isoformat(), "feriado": nome})
        # dias sem pregão na B3 (vésperas de Natal e Ano Novo)
        out.append({"data": date(y, 12, 24).isoformat(), "feriado": "Véspera de Natal (sem pregão B3)"})
        out.append({"data": date(y, 12, 31).isoformat(), "feriado": "Véspera de Ano Novo (sem pregão B3)"})
    return sorted({r["data"]: r for r in out}.values(), key=lambda x: x["data"])


def _salvar_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def gerar_eventos(de: date, ate: date, provedor: str) -> tuple[list[dict], str]:
    if provedor in ("auto", "tradingeconomics"):
        try:
            ev = buscar_tradingeconomics(de, ate)
            if ev:
                return ev, "tradingeconomics"
        except Exception as exc:
            print(f"[AVISO] Trading Economics falhou: {exc}", file=sys.stderr)
        if provedor == "tradingeconomics":
            return [], "tradingeconomics"
    if provedor in ("auto", "finnhub"):
        try:
            ev = buscar_finnhub(de, ate)
            if ev:
                return ev, "finnhub"
        except Exception as exc:
            print(f"[AVISO] Finnhub falhou: {exc}", file=sys.stderr)
        if provedor == "finnhub":
            return [], "finnhub"
    if provedor in ("auto", "fmp"):
        try:
            ev = buscar_fmp(de, ate)
            if ev:
                return ev, "fmp"
        except Exception as exc:
            print(f"[AVISO] FMP falhou: {exc}", file=sys.stderr)
        if provedor == "fmp":
            return [], "fmp"
    if provedor in ("auto", "regras"):
        return buscar_regras(de, ate), "regras_aproximadas"
    raise ValueError(f"Provedor inválido: {provedor}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    ap = argparse.ArgumentParser(description="Atualiza calendário de eventos e feriados B3")
    ap.add_argument("--de", default=None, help="Data inicial YYYY-MM-DD (padrão: hoje)")
    ap.add_argument("--ate", default=None, help="Data final YYYY-MM-DD (padrão: hoje + --dias)")
    ap.add_argument("--dias", type=int, default=30, help="Dias a partir de hoje (padrão: 30)")
    ap.add_argument("--provedor", default="auto",
                    choices=["auto", "tradingeconomics", "finnhub", "fmp", "regras"])
    ap.add_argument("--saida", default=str(EVENTOS_JSON))
    ap.add_argument("--feriados", action="store_true",
                    help="Também gera config/feriados_b3.json para os anos do intervalo")
    args = ap.parse_args()

    hoje = date.today()
    de = date.fromisoformat(args.de) if args.de else hoje
    ate = date.fromisoformat(args.ate) if args.ate else de + timedelta(days=max(1, args.dias))
    if ate < de:
        print("[ERRO] --ate deve ser >= --de", file=sys.stderr)
        return 1

    eventos, fonte = gerar_eventos(de, ate, args.provedor)
    eventos = _dedupe(_filtrar(eventos, de, ate))
    payload = {
        "_nota": ("Gerado por scripts/atualizar_eventos.py. Fonte: " + fonte +
                  ". Fontes 'aprox' são estimativas por regra — não são calendário oficial."),
        "fonte": fonte,
        "atualizado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "eventos": eventos,
    }
    saida = Path(args.saida)
    _salvar_json(saida, payload)
    print(f"[OK] {len(eventos)} eventos ({fonte}) salvos em {saida}")
    for ev in eventos[:10]:
        print(f"  {ev['data']} {ev['inicio']}-{ev['fim']} {ev['label']}")
    if len(eventos) > 10:
        print(f"  ... (+{len(eventos) - 10} eventos)")

    if args.feriados:
        anos = list(range(de.year, ate.year + 1))
        feriados = feriados_b3(anos)
        _salvar_json(FERIADOS_JSON, {
            "_nota": "Feriados nacionais + dias sem pregão B3 (gerado por atualizar_eventos.py).",
            "anos": anos,
            "feriados": feriados,
        })
        print(f"[OK] {len(feriados)} feriados salvos em {FERIADOS_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
