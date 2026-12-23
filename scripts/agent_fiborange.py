#!/usr/bin/env python3
"""
agent_fiborange.py — Agente inteligente FIBORANGE (stdlib puro, sem dependências).

Camadas de decisão autônoma:
  1. SESSÃO (toros horários da B3)  — define quando o agente pode operar
  2. FILTRO DE VOLATILIDADE (canal) — canal muito pequeno = ruído; muito grande = risco
  3. NOTÍCIAS / EVENTOS             — blackout em janelas de alto impacto
  4. SCORE DE GATILHO               — qualidade do rompimento (corpo do candle x canal)
  5. GESTÃO INTELIGENTE DE POSIÇÃO  — parcial 50%, BE com buffer, trailing stop,
     alvos escalonados 100%/200%
  6. SAÍDA DE TEMPO                 — fecha posições no fim da sessão (intraday)

Uso:
  python agent_fiborange.py --selftest     # valida o engine sobre os dados carregados
  python agent_fiborange.py --noticias     # busca notícias de mercado ao vivo (RSS)
"""

from __future__ import annotations

import csv
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_fiborange_mcp import _load_or_generate  # noqa: E402
from ia_supervisor import autoriza, carregar_diretivas, limpar_memo, memo  # noqa: E402

TIME_FMT = "%Y-%m-%d %H:%M"
BASE_DIR = Path(__file__).resolve().parent.parent
EVENTOS_JSON = BASE_DIR / "config" / "eventos_alto_impacto.json"
FERIADOS_JSON = BASE_DIR / "config" / "feriados_b3.json"

# ---------------------------------------------------------------------------
# 1. TOROS HORÁRIOS DA B3 (futuro WIN: 09:00-17:25)
#    (inicio, fim, permitir_entrada, descricao)
# ---------------------------------------------------------------------------
SESSOES_B3 = [
    ("09:00", "09:30", False, "Leilão de abertura - spread alto"),
    ("09:30", "11:30", True,  "Janela 1 - Europa + fluxo forte"),
    ("11:30", "13:00", False, "Almoço - liquidez baixa, chop"),
    ("13:00", "14:00", False, "Transição - aguardar definição"),
    ("14:00", "16:30", True,  "Janela 2 - abertura EUA, maior volume"),
    ("16:30", "17:25", False, "Ajustes de fechamento - sem novas entradas"),
]
FECHO_SESSAO = "17:00"   # hora de sair de tudo (intraday)


def hora_ok(hhmm: str) -> tuple[bool, str]:
    for ini, fim, permitir, desc in SESSOES_B3:
        if ini <= hhmm < fim:
            return permitir, desc
    return False, "fora do pregao"


# ---------------------------------------------------------------------------
# Configuração do agente
# ---------------------------------------------------------------------------
@dataclass
class AgentConfig:
    lookback: int = 20
    atr_min: float = 250.0      # canal mínimo (pts) - filtra ruído
    atr_max: float = 3000.0     # canal máximo — o stop é capado no orçamento diário (R$ 50)
    min_score: float = 0.45     # score mínimo para autorizar entrada
    partial_at: float = 0.618   # fib 61.8%: parcial/BE aos +0.618R (R = risco do trade)
    partial_ratio: float = 0.50 # fecha 50% do volume na parcial
    be_buffer: float = 0.236    # fib 23.6%: BE trava entrada + 0.236R
    trail_at: float = 1.0       # trailing começa aos +1R
    trail_dist: float = 0.382   # fib 38.2%: distância do trailing
    fib_alvo: float = 1.618     # fib: alvo 1 = extensão 161.8% de R
    fib_alvo2: float = 2.618    # fib: alvo 2 = extensão 261.8% de R
    volume: int = 1             # iniciar com 1 contrato (conta pequena)
    stop_pct: float = 0.40      # stop compacto: 40% do canal (risco real por trade)
    filtro_tendencia: bool = True   # só rompimentos a favor da tendência do dia
    confirmar_gatilho: bool = True  # exige confirmação do candle seguinte
    blackout_horas: float = 1.0 # horas de blackout após evento de alto impacto
    # --- gestão de risco, custos e limites ---
    custo_pts: float = 9.0        # custo por contrato round-trip (spread+corretagem+emol.) em pts
    stop_diario: float = 250.0    # R$ 50/dia com 1 contrato (250 pts x R$ 0,20)
    meta_diaria: float = 500.0    # R$ 100/dia — meta atingida, para o dia
    stop_semanal: float = 500.0   # R$ 100/semana — proteção semanal
    protetor_at: float = 0.5     # protege lucro após +0.5R
    protetor_saida: float = 0.1  # sai se recuar a +0.1R
    fib_pullback: bool = True    # fib: entra no recuo de 38.2% do candle rompimento
    fib_nivel: float = 0.382     # fib: nível de recuo para entrada melhor
    fib_espera: int = 3          # candles aguardando o recuo
    # --- integridade do backtest e contrato ---
    tick_value: float = 0.20     # R$ por ponto (WIN mini); ver contracts.py
    intrabar_conservador: bool = True  # assume stop antes de BE/alvo no mesmo candle
    intrabar_modo: str = "cons"        # cons | cor | m5 | m1 — como ordenar os eventos no candle
    blackout_pre_horas: float = 0.5    # bloqueia também antes do evento

# ---------------------------------------------------------------------------
# 3. NOTÍCIAS / EVENTOS DE ALTO IMPACTO
# ---------------------------------------------------------------------------
def load_eventos() -> list[dict]:
    """Carrega o calendário de eventos (config/eventos_alto_impacto.json)."""
    if not EVENTOS_JSON.exists():
        return []
    try:
        data = json.loads(EVENTOS_JSON.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    if isinstance(data, dict):
        return data.get("eventos", [])
    return data


def load_feriados() -> set[str]:
    """Carrega datas sem pregão B3 (config/feriados_b3.json)."""
    if not FERIADOS_JSON.exists():
        return set()
    try:
        data = json.loads(FERIADOS_JSON.read_text(encoding="utf-8-sig"))
    except Exception:
        return set()
    itens = data.get("feriados", []) if isinstance(data, dict) else data
    out: set[str] = set()
    for item in itens:
        if isinstance(item, str):
            out.add(item[:10])
        elif isinstance(item, dict) and item.get("data"):
            out.add(str(item["data"])[:10])
    return out


def eh_feriado(dia: str, feriados: set[str] | None = None) -> bool:
    f = load_feriados() if feriados is None else feriados
    return dia[:10] in f


def em_blackout(dt: datetime, eventos: list[dict], janela_h: float,
                pre_horas: float = 0.0) -> str | None:
    """Rótulo do evento se dt estiver no blackout (pré + janela + esteira)."""
    for ev in eventos:
        try:
            t0 = datetime.strptime(f"{ev['data']} {ev['inicio']}", TIME_FMT)
            t1 = datetime.strptime(f"{ev['data']} {ev['fim']}", TIME_FMT)
        except Exception:
            continue
        if pre_horas > 0 and -pre_horas <= (dt - t0).total_seconds() / 3600.0 < 0:
            return f"{ev['label']} (pre-evento)"
        if t0 <= dt <= t1:
            return ev["label"]
        if 0 <= (dt - t1).total_seconds() / 3600.0 < janela_h:
            return f"{ev['label']} (esteira pos-evento)"
    return None


FEEDS_RSS = [
    "https://br.investing.com/rss/news_25.rss",   # mercados de ações
    "https://br.investing.com/rss/news_14.rss",   # economia/macro
]
PALAVRAS_IMPACTO = ["Copom", "Selic", "Fed", "juros", "IPCA", "PIB", "infla",
                    "dólar", "tarifa", "payroll", "Banco Central"]


def buscar_noticias() -> list[dict]:
    """Baixa manchetes ao vivo (RSS) — modo real-time do agente."""
    out: list[dict] = []
    for url in FEEDS_RSS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                xml = r.read().decode("utf-8", errors="replace")
        except Exception:
            continue
        for chunk in xml.split("<item>")[1:]:
            tm = re.search(r"<title>(.*?)<", chunk, re.S)
            pm = re.search(r"<pubDate>(.*?)<", chunk, re.S)
            if not tm:
                continue
            titulo = tm.group(1).strip()
            impacto = [w for w in PALAVRAS_IMPACTO if w.lower() in titulo.lower()]
            out.append({
                "titulo": titulo,
                "quando": pm.group(1).strip() if pm else "?",
                "impacto": impacto,
                "fonte": url.rsplit("/", 1)[-1],
            })
    return out


# ---------------------------------------------------------------------------
# 4. SCORE DO GATILHO (qualidade do rompimento)
# ---------------------------------------------------------------------------
def score_gatilho(c: Any, size: float) -> float:
    """0-1: corpo do candle rompendo o canal + proporção do canal."""
    body = abs(c.close - c.open)
    corpo = min(body / size, 1.0) if size > 0 else 0.0
    fundo = min(size / 800.0, 1.0)   # canal >= 800 pts = fundo ideal
    return round(0.6 * corpo + 0.4 * fundo, 3)


# ---------------------------------------------------------------------------
# 4b. ORDEM DOS EVENTOS DENTRO DO CANDLE M15
#     Com M15 não se sabe se o preço subiu antes de cair (dentro do candle).
#     intrabar_modo decide como resolver quando stop e nível de BE são tocados
#     no mesmo candle: cons (pior caso), cor (heurística) ou m5 (evidência).
# ---------------------------------------------------------------------------
def _m5_csv_path() -> Path:
    """CSV M5 (resolvido em runtime, como MOCK_DATA_CSV)."""
    return Path(os.environ.get("MOCK_M5_CSV") or (BASE_DIR / "data" / "BVSP_M5.csv"))


def _m1_csv_path() -> Path:
    """CSV M1 (resolvido em runtime, como MOCK_DATA_CSV)."""
    return Path(os.environ.get("MOCK_M1_CSV") or (BASE_DIR / "data" / "BVSP_M1.csv"))


def carregar_tf(path: Path) -> dict[str, tuple[float, float]]:
    """Lê candles de um CSV (time -> (high, low)). Vazio se o arquivo não existe."""
    if not path.exists():
        return {}
    dados: dict[str, tuple[float, float]] = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                dados[row["time"]] = (float(row["high"]), float(row["low"]))
            except (KeyError, ValueError):
                continue
    return dados


def carregar_m5(path: Path | None = None) -> dict[str, tuple[float, float]]:
    return carregar_tf(path or _m5_csv_path())


def carregar_m1(path: Path | None = None) -> dict[str, tuple[float, float]]:
    return carregar_tf(path or _m1_csv_path())


def _construir_oracle(candles: list[Any], subs_map: dict[str, tuple[float, float]],
                      passo_min: int) -> dict[str, str]:
    """Mapeia candle M15 -> ordem dos extremos segundo candles menores."""
    if not subs_map:
        return {}
    oracle: dict[str, str] = {}
    for c in candles:
        try:
            t0 = datetime.strptime(c.time, TIME_FMT)
        except (ValueError, AttributeError):
            continue
        subs = []
        for k in range(15 // passo_min):
            key = (t0 + timedelta(minutes=passo_min * k)).strftime(TIME_FMT)
            if key in subs_map:
                subs.append(subs_map[key])
        if not subs:
            continue
        run_h, run_l = -float("inf"), float("inf")
        hi = lo = None
        for idx, (h, l) in enumerate(subs):
            run_h, run_l = max(run_h, h), min(run_l, l)
            if hi is None and run_h >= c.high - 0.15:
                hi = idx
            if lo is None and run_l <= c.low + 0.15:
                lo = idx
        if hi is None or lo is None:
            continue
        oracle[c.time] = "high_first" if hi < lo else "low_first" if lo < hi else "amb"
    return oracle


def construir_oracle_m5(candles: list[Any],
                        m5: dict[str, tuple[float, float]] | None = None) -> dict[str, str]:
    """Mapeia candle M15 -> 'high_first' | 'low_first' | 'amb' usando os M5 internos.

    Sem CSV M5 (ou sem candles correspondentes) devolve {} e o motor cai no
    modo conservador.
    """
    return _construir_oracle(candles, m5 if m5 is not None else carregar_m5(), 5)


def construir_oracle_m1(candles: list[Any],
                        m1: dict[str, tuple[float, float]] | None = None) -> dict[str, str]:
    """Como o oracle M5, mas com candles M1 (mais fino: resolve o que o M5 não resolve)."""
    return _construir_oracle(candles, m1 if m1 is not None else carregar_m1(), 1)


def ordem_intrabar(cfg: AgentConfig, k: Any, side: str,
                   oracle_m5: dict[str, str] | None = None) -> bool:
    """True = assumir o STOP antes de qualquer promoção de BE no mesmo candle.

    - intrabar_conservador=False → sempre False (cenário otimista, só p/ comparação)
    - intrabar_modo='cons' → sempre True (pior caso; padrão honesto)
    - intrabar_modo='cor'  → heurística: candle de alta assume fundo antes do topo
    - intrabar_modo='m5'   → evidência dos candles M5; não resolvido → conservador
    - intrabar_modo='m1'   → M1 (fallback M5); não resolvido → conservador
    """
    if not cfg.intrabar_conservador:
        return False
    modo = cfg.intrabar_modo
    if modo == "cor":
        alta = k.close >= k.open
        return alta if side == "BUY" else not alta
    if modo in ("m5", "m1") and oracle_m5:
        ordem = oracle_m5.get(k.time)
        if ordem == "high_first":
            return side == "SELL"
        if ordem == "low_first":
            return side == "BUY"
    return True


# ---------------------------------------------------------------------------
# 5. ENGINE — simulação com gestão inteligente de posição
# ---------------------------------------------------------------------------
def run_agent_backtest(cfg: AgentConfig, hour_start: int = 0, hour_end: int = 24,
                       eventos: list[dict] | None = None,
                       limpar_memo_inicio: bool = False) -> tuple[list[dict], dict]:
    candles = _load_or_generate()
    n = len(candles)
    oracle_m5: dict[str, str] = {}
    if cfg.intrabar_conservador and cfg.intrabar_modo in ("m5", "m1"):
        oracle_m5 = construir_oracle_m5(candles)
        if cfg.intrabar_modo == "m1":
            # M1 é mais fino: sobrescreve o M5 onde houver resolução
            for t, ordem in construir_oracle_m1(candles).items():
                if ordem != "amb":
                    oracle_m5[t] = ordem
    ev = eventos if eventos is not None else load_eventos()
    trades: list[dict] = []
    feriados = load_feriados()
    skips = {"sessao": 0, "volatilidade": 0, "blackout": 0, "score": 0,
             "fim_semana": 0, "feriado": 0}
    pnl_dia: dict[str, float] = {}
    pnl_semana: dict[str, float] = {}
    # --- camada 7: IA supervisora (Cline) — diretivas em tempo real ---
    sup = carregar_diretivas()
    trades_por_dia: dict[str, int] = {}
    if limpar_memo_inicio:
        limpar_memo()
    # pré-computa timestamps/horários (performance: evita strptime no loop)
    dts = [datetime.strptime(c.time, TIME_FMT) for c in candles]
    horas = [dt.strftime("%H:%M") for dt in dts]
    dias_str = [dt.strftime("%Y-%m-%d") for dt in dts]

    i = cfg.lookback
    while i < n - 1:
        c = candles[i]
        t = dts[i]
        if t.weekday() >= 5:
            skips["fim_semana"] += 1
            i += 1
            continue
        if dias_str[i] in feriados:
            skips["feriado"] += 1
            i += 1
            continue
        if not (hour_start <= t.hour < hour_end):
            i += 1
            continue

        window = candles[i - cfg.lookback:i]
        high = max(x.high for x in window)
        low = min(x.low for x in window)
        size = high - low
        side = "BUY" if c.close > high else "SELL" if c.close < low else None
        if side is None:
            i += 1
            continue

        # --- camadas de decisão do agente ---
        ok, _desc = hora_ok(horas[i])
        if not ok:
            skips["sessao"] += 1
            i += 1
            continue
        if size < cfg.atr_min or size > cfg.atr_max:
            skips["volatilidade"] += 1
            i += 1
            continue
        if em_blackout(t, ev, cfg.blackout_horas, cfg.blackout_pre_horas):
            skips["blackout"] += 1
            i += 1
            continue
        sc = score_gatilho(c, size)
        if sc < cfg.min_score:
            skips["score"] += 1
            i += 1
            continue

        # --- limites diários/semanais (circuit breakers) ---
        dia = t.strftime("%Y-%m-%d")
        semana = f"{t.isocalendar()[0]}-S{t.isocalendar()[1]:02d}"
        if pnl_dia.get(dia, 0.0) <= -cfg.stop_diario or pnl_dia.get(dia, 0.0) >= cfg.meta_diaria:
            skips["limite_diario"] = skips.get("limite_diario", 0) + 1
            i += 1
            continue
        if pnl_semana.get(semana, 0.0) <= -cfg.stop_semanal:
            skips["limite_semanal"] = skips.get("limite_semanal", 0) + 1
            i += 1
            continue
        # --- filtro de tendência: só rompimento a favor da tendência do dia ---
        if cfg.filtro_tendencia:
            media = sum(x.close for x in window) / len(window)
            if side == "BUY" and c.close <= media:
                skips["tendencia"] = skips.get("tendencia", 0) + 1
                i += 1
                continue
            if side == "SELL" and c.close >= media:
                skips["tendencia"] = skips.get("tendencia", 0) + 1
                i += 1
                continue
        # --- confirmação: candle seguinte fora do canal (só quando não há pullback) ---
        entry_candle = candles[i + 1]
        if cfg.confirmar_gatilho and not cfg.fib_pullback:
            if not ((side == "BUY" and entry_candle.close > high)
                    or (side == "SELL" and entry_candle.close < low)):
                skips["confirmacao"] = skips.get("confirmacao", 0) + 1
                i += 1
                continue
        vol = cfg.volume
        # --- fib: entrada no recuo de 38.2% do candle de rompimento ---
        if cfg.fib_pullback:
            body = max(1.0, abs(c.close - c.open))
            if side == "BUY":
                nivel = c.close - cfg.fib_nivel * body
                entry = None
                for jj in range(i + 1, min(i + 1 + cfg.fib_espera, n)):
                    if candles[jj].low <= nivel:
                        entry = nivel
                        break
                if entry is None:
                    skips["fib_sem_pullback"] = skips.get("fib_sem_pullback", 0) + 1
                    i += 1
                    continue
            else:
                nivel = c.close + cfg.fib_nivel * body
                entry = None
                for jj in range(i + 1, min(i + 1 + cfg.fib_espera, n)):
                    if candles[jj].high >= nivel:
                        entry = nivel
                        break
                if entry is None:
                    skips["fib_sem_pullback"] = skips.get("fib_sem_pullback", 0) + 1
                    i += 1
                    continue
        else:
            entry = entry_candle.open
        # --- camada 7: IA supervisora autoriza? ---
        ok_ia, motivo_ia = autoriza(sup, side, dia, trades_por_dia.get(dia, 0))
        if not ok_ia:
            skips[motivo_ia] = skips.get(motivo_ia, 0) + 1
            i += 1
            continue
        vol = max(1, int(vol * float(sup.get("fator_volume", 1.0))))
        # --- R = risco real do trade em pts (capado no orçamento do dia) ---
        R = min(cfg.stop_pct * size, cfg.stop_diario / max(1, vol))
        if side == "BUY":
            stop = entry - R
            t1 = entry + cfg.fib_alvo * R
            t2 = entry + cfg.fib_alvo2 * R
        else:
            stop = entry + R
            t1 = entry - cfg.fib_alvo * R
            t2 = entry - cfg.fib_alvo2 * R

        closed_pts = 0.0
        custo = cfg.custo_pts * vol
        vol_restante = vol
        be_done = trailing = parcial = False
        protegido = False
        mfe = mae = 0.0
        melhor_hora = ""
        exit_price = None
        exit_j = None
        motivo = "fim_dados"
        j = i + 1
        while j < n:
            k = candles[j]
            if side == "BUY":
                if k.high - entry > mfe:
                    mfe = k.high - entry
                    melhor_hora = k.time
                mae = max(mae, entry - k.low)
            else:
                if entry - k.low > mfe:
                    mfe = entry - k.low
                    melhor_hora = k.time
                mae = max(mae, k.high - entry)
            if horas[j] >= FECHO_SESSAO:
                exit_price, exit_j, motivo = k.close, j, "tempo"
            if j + 1 < n and candles[j + 1].time[:10] != k.time[:10]:
                # último candle do dia — fecha tudo antes do fechamento (intraday)
                exit_price, exit_j, motivo = k.close, j, "fim_dia"
                break
            if side == "BUY":
                # modo conservador: se o candle tocou o stop atual, assume que
                # o stop veio ANTES de qualquer promoção de BE no mesmo candle.
                if k.low <= stop and ordem_intrabar(cfg, k, "BUY", oracle_m5):
                    exit_price, exit_j = stop, j
                    motivo = "trailing" if trailing else ("be" if be_done else "stop")
                    break
                # BE/parcial: com volume=1 não há parcial (int(0.5)=0); o que
                # atua é o "BE lock" em +be_buffer*R após tocar partial_at*R.
                if not be_done and (k.high - entry) / R >= cfg.partial_at:
                    px = entry + cfg.partial_at * R
                    fechado = int(vol * cfg.partial_ratio)
                    if fechado > 0:
                        closed_pts += (px - entry) * fechado
                        vol_restante -= fechado
                    stop = entry + cfg.be_buffer * R
                    be_done = True
                    parcial = fechado > 0
                if k.low <= stop:
                    exit_price, exit_j = stop, j
                    motivo = "trailing" if trailing else ("be" if be_done else "stop")
                    break
                # filtro de reversão: fechou fraco de volta ao nível do BE
                if be_done and (k.close - entry) / R <= cfg.be_buffer:
                    exit_price, exit_j, motivo = k.close, j, "reversao"
                    break
                if protegido and (k.close - entry) / R <= cfg.protetor_saida:
                    exit_price, exit_j, motivo = k.close, j, "protetor"
                    break
                if not protegido and (k.high - entry) / R >= cfg.protetor_at:
                    protegido = True
                if not trailing and k.high >= t1:
                    exit_price, exit_j, motivo = t1, j, "alvo1"
                    break
                if be_done:
                    if (k.close - entry) / R >= cfg.trail_at:
                        trailing = True
                    if trailing:
                        stop = max(stop, k.close - cfg.trail_dist * R)
                if k.high >= t2:
                    exit_price, exit_j, motivo = t2, j, "alvo2"
                    break
            else:
                # SELL: modo conservador checa o stop atual antes do BE
                if k.high >= stop and ordem_intrabar(cfg, k, "SELL", oracle_m5):
                    exit_price, exit_j = stop, j
                    motivo = "trailing" if trailing else ("be" if be_done else "stop")
                    break
                # BE/parcial (SELL) — mesma observação sobre volume=1
                if not be_done and (entry - k.low) / R >= cfg.partial_at:
                    px = entry - cfg.partial_at * R
                    fechado = int(vol * cfg.partial_ratio)
                    if fechado > 0:
                        closed_pts += (entry - px) * fechado
                        vol_restante -= fechado
                    stop = entry - cfg.be_buffer * R
                    be_done = True
                    parcial = fechado > 0
                if k.high >= stop:
                    exit_price, exit_j = stop, j
                    motivo = "trailing" if trailing else ("be" if be_done else "stop")
                    break
                # filtro de reversão (SELL)
                if be_done and (entry - k.close) / R <= cfg.be_buffer:
                    exit_price, exit_j, motivo = k.close, j, "reversao"
                    break
                if protegido and (entry - k.close) / R <= cfg.protetor_saida:
                    exit_price, exit_j, motivo = k.close, j, "protetor"
                    break
                if not protegido and (entry - k.low) / R >= cfg.protetor_at:
                    protegido = True
                if not trailing and k.low <= t1:
                    exit_price, exit_j, motivo = t1, j, "alvo1"
                    break
                if be_done:
                    if (entry - k.close) / R >= cfg.trail_at:
                        trailing = True
                    if trailing:
                        stop = min(stop, k.close + cfg.trail_dist * R)
                if k.low <= t2:
                    exit_price, exit_j, motivo = t2, j, "alvo2"
                    break
            j += 1
        if exit_price is None:
            exit_price, exit_j = candles[-1].close, n - 1
        pts_restante = ((exit_price - entry) if side == "BUY"
                        else (entry - exit_price)) * vol_restante
        pts = closed_pts + pts_restante - custo
        pnl_dia[dia] = pnl_dia.get(dia, 0.0) + pts
        pnl_semana[semana] = pnl_semana.get(semana, 0.0) + pts
        trades.append({
            "gatilho": c.time,
            "entrada": entry_candle.time,
            "saida": candles[exit_j].time,
            "lado": side,
            "score": sc,
            "volume": vol,
            "preco_entrada": round(entry, 1),
            "preco_saida": round(exit_price, 1),
            "parcial": parcial,
            "trailing": trailing,
            "motivo": motivo,
            "mfe": round(mfe, 1),
            "melhor_hora": melhor_hora,
            "mae": round(mae, 1),
            "R": round(R, 1),
            "pontos": round(pts, 1),
            "r_multiplo": round(pts / R, 2) if R > 0 else 0.0,
            "brl": round(pts * cfg.tick_value, 2),
            "tick_value": cfg.tick_value,
            "resultado": "WIN" if pts > 0.01 else "LOSS" if pts < -0.01 else "BE",
        })
        trades_por_dia[dia] = trades_por_dia.get(dia, 0) + 1
        memo("entrada", {
            "gatilho": c.time, "lado": side, "volume": vol,
            "resultado": "WIN" if pts > 0.01 else "LOSS" if pts < -0.01 else "BE",
            "pontos": round(pts, 1), "motivo": motivo,
        }, sup)
        i = exit_j + 1
    wins = [t for t in trades if t["resultado"] == "WIN"]
    losses = [t for t in trades if t["resultado"] == "LOSS"]
    bes = [t for t in trades if t["resultado"] == "BE"]
    por_hora: dict[str, dict] = {}
    por_motivo: dict[str, dict] = {}
    for tr in trades:
        h = tr["gatilho"][11:13] + "h"
        por_hora.setdefault(h, {"n": 0, "pts": 0.0})
        por_hora[h]["n"] += 1
        por_hora[h]["pts"] += tr["pontos"]
        m = tr["motivo"]
        por_motivo.setdefault(m, {"n": 0, "pts": 0.0, "wins": 0, "losses": 0})
        por_motivo[m]["n"] += 1
        por_motivo[m]["pts"] += tr["pontos"]
        if tr["resultado"] == "WIN":
            por_motivo[m]["wins"] += 1
        elif tr["resultado"] == "LOSS":
            por_motivo[m]["losses"] += 1
    gross_win = sum(t["pontos"] for t in wins)
    gross_loss = sum(t["pontos"] for t in losses)
    avg_win = (gross_win / len(wins)) if wins else 0.0
    avg_loss = (gross_loss / len(losses)) if losses else 0.0
    avg_r = (sum(t["r_multiplo"] for t in trades) / len(trades)) if trades else 0.0
    stats = {
        "candles": n,
        "periodo": f"{candles[0].time} -> {candles[-1].time}",
        "janela": f"{hour_start:02d}:00-{hour_end:02d}:00",
        "lookback": cfg.lookback,
        "intrabar_modo": cfg.intrabar_modo if cfg.intrabar_conservador else "otim",
        "entradas": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "be": len(bes),
        "parciais": sum(1 for t in trades if t["parcial"]),
        "trailings": sum(1 for t in trades if t["trailing"]),
        "pontos_ganhos": round(sum(t["pontos"] for t in wins), 1),
        "pontos_perdidos": round(sum(t["pontos"] for t in losses), 1),
        "pontos_liquido": round(sum(t["pontos"] for t in trades), 1),
        "brl_liquido": round(sum(t["brl"] for t in trades), 2),
        "custos_pts": round(len(trades) * cfg.custo_pts * cfg.volume, 1),
        "win_rate_pct": round(100.0 * len(wins) / len(trades), 1) if trades else 0.0,
        "profit_factor": round(gross_win / abs(gross_loss), 2) if gross_loss < 0 else None,
        "expectancy_R": round(avg_r, 3),
        "avg_win_pts": round(avg_win, 1),
        "avg_loss_pts": round(avg_loss, 1),
        "por_motivo": por_motivo,
        "por_hora": por_hora,
        "skips": skips,
        "eventos": len(ev),
        "ia_supervisor": {
            "modo": sup.get("modo"),
            "vetar_direcao": sup.get("vetar_direcao", []),
            "max_trades_dia": sup.get("max_trades_dia"),
            "fator_volume": sup.get("fator_volume"),
            "observacoes": sup.get("observacoes", ""),
        },
    }
    return trades, stats


# ---------------------------------------------------------------------------
# PERFIS DE TRADING (salvos — escolha com --perfil)
# ---------------------------------------------------------------------------
def perfil_conservador() -> AgentConfig:
    """Conservador: risco R$ 50, alvo 161.8% do risco, sai cedo e garante."""
    cfg = AgentConfig()
    cfg.min_score = 0.55
    return cfg


def perfil_assertivo() -> AgentConfig:
    """
    Foca em CAPTURAR OS GRANDES MOVIMENTOS (MFE):
      - parcial aos +38.2%R (garante lucro cedo)
      - BE aos +23.6%R
      - alvo 1 = 261.8%R, alvo 2 = 423.6%R (deixa correr)
      - trailing começa aos +61.8%R com distância folgada (61.8%R)
    """
    cfg = AgentConfig()
    cfg.min_score = 0.45
    cfg.partial_at = 0.382      # fecha 50% da mão aos +38.2%R (lucro garantido)
    cfg.be_buffer = 0.236       # BE aos +23.6%R
    cfg.trail_at = 0.618        # trailing começa aos +61.8%R
    cfg.trail_dist = 0.618      # distância folgada — não tira no primeiro ruído
    cfg.fib_alvo = 2.618        # alvo 1 = extensão 261.8% do risco
    cfg.fib_alvo2 = 4.236       # alvo 2 = extensão 423.6% do risco
    cfg.protetor_at = 0.5       # protege lucro após +0.5R
    cfg.protetor_saida = 0.1    # sai se recuar a +0.1R
    return cfg


def perfil_equilibrado() -> AgentConfig:
    """Meio-termo: alvo 200% do risco com trailing moderado."""
    cfg = AgentConfig()
    cfg.min_score = 0.50
    cfg.partial_at = 0.50
    cfg.be_buffer = 0.236
    cfg.trail_at = 0.8
    cfg.trail_dist = 0.5
    cfg.fib_alvo = 2.0
    cfg.fib_alvo2 = 3.236
    cfg.protetor_at = 0.5
    cfg.protetor_saida = 0.15
    return cfg


PERFIS = {
    "conservador": perfil_conservador,
    "conservador_55": perfil_conservador,
    "moderado": perfil_equilibrado,
    "equilibrado": perfil_equilibrado,
    "equilibrado_50": perfil_equilibrado,
    "assertivo": perfil_assertivo,
    "assertivo_45": perfil_assertivo,
    "agressivo": perfil_assertivo,
    "custom": perfil_conservador,
}


def perfil(nome: str) -> AgentConfig:
    """Retorna a config do perfil escolhido (default: conservador)."""
    fn = PERFIS.get((nome or "conservador").lower())
    if fn is None:
        raise ValueError(f"Perfil invalido: {nome}. Disponiveis: {list(PERFIS)}")
    return fn()


def _selftest() -> int:
    print("=== AGENTE FIBORANGE — selftest (sessões completas) ===")
    trades, stats = run_agent_backtest(AgentConfig())
    print(f"Periodo: {stats['periodo']} ({stats['candles']} candles)")
    print(f"Entradas: {stats['entradas']} | WIN: {stats['wins']} | "
          f"LOSS: {stats['losses']} | BE: {stats['be']}")
    print(f"Parciais: {stats['parciais']} | Trailing: {stats['trailings']}")
    print(f"Pts ganhos: {stats['pontos_ganhos']} | perdidos: {stats['pontos_perdidos']}")
    print(f"Liquido: {stats['pontos_liquido']} pts (R$ {stats['brl_liquido']})")
    print(f"Gatilhos bloqueados pelo agente: {stats['skips']}")
    print(f"Eventos no calendario: {stats['eventos']}")
    print("Por hora de gatilho:")
    for h, v in sorted(stats["por_hora"].items()):
        print(f"  {h}: {v['n']:>2} entradas | {v['pts']:+.1f} pts")
    return 0


def _noticias() -> int:
    print("=== NOTICIAS DE MERCADO (RSS ao vivo) ===")
    itens = buscar_noticias()
    if not itens:
        print("Nenhum feed acessivel agora (verifique conexao).")
        return 0
    for it in itens[:15]:
        tag = f" [IMPACTO: {', '.join(it['impacto'])}]" if it["impacto"] else ""
        print(f"- {it['titulo']}{tag}")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if "--selftest" in sys.argv:
        return _selftest()
    if "--noticias" in sys.argv:
        return _noticias()
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
