#!/usr/bin/env python3
"""
auto_trader.py - SISTEMA AUTONOMO FIBORANGE (vigilante de pregao)
==================================================================

Voce configura UMA VEZ (perfil, token da IA, fonte de dados, conta) e o
sistema passa a OPERAR SOZINHO durante o horario da B3, com supervisao
de uma IA (Anthropic/OpenAI) chamada via API real.

Arquitetura "cerebro duplo" 100% autonoma:
  IA SUPERVISORA (API real - Anthropic/OpenAI com seu token)
    - recebe o contexto do mercado (canal, gatilho, PnL, direcao)
    - responde com diretivas JSON (modo, veto, limite, volume)
  VIGILANTE (auto_trader.py - loop a cada N segundos nas janelas da B3)
    - atualiza candles M15 (Yahoo ao vivo ou CSV)
    - detecta gatilho FIBORANGE (canal + score + tendencia)
    - consulta a IA -> autoriza?
    - executa no mock (demo) e gerencia posicao (stop/alvo/BE/fim de dia)

Comandos:
  python auto_trader.py --setup        # assistente de configuracao
  python auto_trader.py --run          # inicia o vigilante de pregao
  python auto_trader.py --status       # mostra estado atual
  python auto_trader.py --stop         # para com seguranca
  python auto_trader.py --selftest     # testa config/IA/dados sem operar
"""

from __future__ import annotations

import json
import os
import sys
import time
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mock_fiborange_mcp import (  # noqa: E402
    TICK_VALUE,
    _load_or_generate,
    _t_close_position,
    _t_get_account_info,
    _t_get_positions,
    _t_modify_position,
    _t_send_order,
)
from agent_fiborange import (  # noqa: E402
    FECHO_SESSAO,
    eh_feriado,
    em_blackout,
    hora_ok,
    load_eventos,
    perfil,
    score_gatilho,
)
from ia_supervisor import (  # noqa: E402
    DIRETIVAS_PADRAO,
    carregar_diretivas,
    memo,
)

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_JSON = BASE_DIR / "config" / "auto_trader.json"
STATE_JSON = BASE_DIR / "logs" / "auto_trader_state.json"
LOG_FILE = BASE_DIR / "logs" / "auto_trader.log"
STOP_FLAG = BASE_DIR / "logs" / ".auto_trader_stop"
LOCK_FILE = BASE_DIR / "logs" / ".auto_trader.lock"

CONFIG_PADRAO: dict[str, Any] = {
    "perfil": "equilibrado_50",
    "modo_execucao": "live",
    "fonte_dados": "ao_vivo",
    "csv_path": "data/WIN$N_M15.csv",
    "csv_path_dolar": "data/BRL=X_M15.csv",
    "symbol": "WIN$N",
    "symbols": ["WIN$N", "BRL=X"],
    "proxy_symbol": "^BVSP",
    "proxy_symbol_dolar": "BRL=X",
    "ia": {
        "provedor": "openrouter",
        "modelo": "openrouter/auto",
        "api_key": "",
        "url": "https://openrouter.ai/api/v1",
        "max_tokens": 300,
        "temperatura": 0.2,
    },
    "loop": {
        "check_segundos": 60,
        "horario_inicio": "09:30",
        "horario_fim": "16:30",
        "dias_semana": [0, 1, 2, 3, 4],
    },
    "seguranca": {
        "exigir_dados_frescos": True,
        "max_idade_minutos": 60,
        "lock_instancia": True,
    },
    "risco": {
        "risk_mode": "isolated",      # "isolated" (por símbolo) | "combined" (soma P&L de todos)
        "volume": 1,
        "stop_diario_brl": 50.0,
        "meta_diaria_brl": 100.0,
        "symbols": {
            "WIN$N": {"volume": 1, "stop_diario_brl": 50.0, "meta_diaria_brl": 100.0},
            "BRL=X": {"volume": 1, "stop_diario_brl": 50.0, "meta_diaria_brl": 100.0},
        },
    },
}


# ---------------------------------------------------------------------------
# Persistencia (config + estado + log)
# ---------------------------------------------------------------------------
def _clonar(cfg: dict[str, Any]) -> dict[str, Any]:
    """Copia profunda para nunca compartilhar referencias com CONFIG_PADRAO."""
    return deepcopy(cfg)


def carregar_config() -> dict[str, Any]:
    if CONFIG_JSON.exists():
        try:
            base = json.loads(CONFIG_JSON.read_text(encoding="utf-8"))
            merged = {**CONFIG_PADRAO, **base}
            merged["ia"] = {**CONFIG_PADRAO["ia"], **base.get("ia", {})}
            merged["loop"] = {**CONFIG_PADRAO["loop"], **base.get("loop", {})}
            merged["seguranca"] = {**CONFIG_PADRAO["seguranca"],
                                   **base.get("seguranca", {})}
            merged["risco"] = {**CONFIG_PADRAO["risco"], **base.get("risco", {})}
            merged["risco"]["symbols"] = {
                **CONFIG_PADRAO["risco"]["symbols"],
                **base.get("risco", {}).get("symbols", {}),
            }
            return merged
        except Exception as exc:
            print(f"[AVISO] config invalida ({exc}); usando padrao.")
    return _clonar(CONFIG_PADRAO)


def salvar_config(cfg: dict[str, Any]) -> None:
    CONFIG_JSON.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_JSON.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Configuracao salva em: {CONFIG_JSON}")


def carregar_estado() -> dict[str, Any]:
    if STATE_JSON.exists():
        try:
            est = json.loads(STATE_JSON.read_text(encoding="utf-8"))
            est.setdefault("pnl_brl_por_simbolo", {})
            est.setdefault("pnl_pts_por_simbolo", {})
            est.setdefault("trades_por_simbolo", {})
            return est
        except Exception:
            pass
    return {"posicao": None, "trades_hoje": 0, "pnl_hoje_pts": 0.0,
            "pnl_brl_por_simbolo": {}, "pnl_pts_por_simbolo": {},
            "trades_por_simbolo": {},
            "ultimo_sinal": None, "ultimo_check": None, "iniciado_em": None}


# ---------------------------------------------------------------------------
# Modo de risco: "isolated" (limite por simbolo) x "combined" (soma de todos)
# ---------------------------------------------------------------------------
def simbolos_ativos(cfg: dict[str, Any]) -> list[str]:
    syms = cfg.get("symbols") or [cfg.get("symbol", "WIN$N")]
    return [str(s) for s in syms if str(s).strip()] or ["WIN$N"]


def limites_simbolo(cfg: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Limites (volume/stop/meta) de um simbolo, com fallback p/ o global."""
    risco = cfg.get("risco", {})
    base = {
        "volume": risco.get("volume", 1),
        "stop_diario_brl": risco.get("stop_diario_brl", 50.0),
        "meta_diaria_brl": risco.get("meta_diaria_brl", 100.0),
    }
    por_simbolo = (risco.get("symbols") or {}).get(symbol, {})
    return {**base, **por_simbolo}


def pnl_brl_simbolo(estado: dict[str, Any], symbol: str) -> float:
    por = estado.get("pnl_brl_por_simbolo") or {}
    if symbol in por:
        return float(por[symbol])
    pts = (estado.get("pnl_pts_por_simbolo") or {}).get(symbol)
    if pts is not None:
        return float(pts) * TICK_VALUE
    if len(simbolos_ativos({"symbols": [symbol]})) == 1 and not por:
        return float(estado.get("pnl_hoje_pts", 0.0)) * TICK_VALUE
    return 0.0


def pnl_brl_total(estado: dict[str, Any]) -> float:
    por = estado.get("pnl_brl_por_simbolo") or {}
    if por:
        return float(sum(float(v) for v in por.values()))
    return float(estado.get("pnl_hoje_pts", 0.0)) * TICK_VALUE


def verificar_limites(cfg: dict[str, Any], estado: dict[str, Any],
                      symbol: str) -> tuple[bool, str]:
    """True = bloqueado. isolated: checa so o simbolo; combined: checa a soma."""
    modo = str(cfg.get("risco", {}).get("risk_mode", "isolated")).lower()
    if modo == "combined":
        risco = cfg.get("risco", {})
        total = pnl_brl_total(estado)
        if total >= float(risco.get("meta_diaria_brl", 100.0)):
            return True, f"meta combinada atingida (R$ {total:+.2f})"
        if total <= -float(risco.get("stop_diario_brl", 50.0)):
            return True, f"stop combinado atingido (R$ {total:+.2f})"
        return False, ""
    lim = limites_simbolo(cfg, symbol)
    pnl = pnl_brl_simbolo(estado, symbol)
    if pnl >= float(lim["meta_diaria_brl"]):
        return True, f"meta de {symbol} atingida (R$ {pnl:+.2f})"
    if pnl <= -float(lim["stop_diario_brl"]):
        return True, f"stop de {symbol} atingido (R$ {pnl:+.2f})"
    return False, ""


def salvar_estado(st: dict[str, Any]) -> None:
    """Escrita atômica do estado (tmp + replace) para evitar JSON corrompido."""
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_JSON.with_suffix(STATE_JSON.suffix + ".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_JSON)


def _api_key(ia: dict[str, Any]) -> str:
    """Chave da IA: config ou variável de ambiente (mais segura)."""
    chave = (ia.get("api_key") or "").strip()
    if chave:
        return chave
    provedor = (ia.get("provedor") or "").strip().lower()
    envs = {
        "openrouter": ("OPENROUTER_API_KEY",),
        "openai": ("OPENAI_API_KEY",),
        "anthropic": ("ANTHROPIC_API_KEY",),
        "deepseek": ("DEEPSEEK_API_KEY",),
        "gemini": ("GEMINI_API_KEY",),
        "cohere": ("COHERE_API_KEY",),
    }
    for var in envs.get(provedor, ()):
        val = (os.environ.get(var) or "").strip()
        if val:
            return val
    return ""


def _adquirir_lock() -> bool:
    """Garante instância única do vigilante (arquivo com PID)."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    if LOCK_FILE.exists():
        try:
            pid = int(LOCK_FILE.read_text(encoding="utf-8").strip())
            if pid > 0:
                os.kill(pid, 0)
                return False
        except (ValueError, OSError, ProcessLookupError):
            pass
        try:
            LOCK_FILE.unlink()
        except OSError:
            return False
    try:
        fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        return True
    except FileExistsError:
        return False


def _liberar_lock() -> None:
    try:
        if LOCK_FILE.exists():
            LOCK_FILE.unlink()
    except OSError:
        pass


def validar_frescor(cfg: dict[str, Any], candles: list[Any]) -> tuple[bool, str]:
    """Bloqueia operação com dados antigos/atrasados em fontes ao vivo."""
    seg = cfg.get("seguranca", {})
    if not seg.get("exigir_dados_frescos", True):
        return True, "checagem desabilitada"
    if cfg.get("fonte_dados") == "sintetico":
        return True, "fonte sintetica (mock)"
    if not candles:
        return False, "sem candles"
    try:
        ultimo = datetime.strptime(candles[-1].time, "%Y-%m-%d %H:%M")
    except Exception:
        return False, "timestamp invalido no ultimo candle"
    idade = (datetime.now() - ultimo).total_seconds() / 60.0
    max_idade = float(seg.get("max_idade_minutos", 60))
    if idade > max_idade:
        return False, f"dados atrasados: ultimo candle {candles[-1].time} ({idade:.0f} min)"
    if idade < -5:
        return False, f"ultimo candle no futuro: {candles[-1].time}"
    return True, "ok"


def log(msg: str) -> None:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 1. ASSISTENTE DE CONFIGURACAO (--setup)
# ---------------------------------------------------------------------------
def _perguntar(texto: str, padrao: str) -> str:
    try:
        v = input(f"{texto} [{padrao}]: ").strip()
        return v if v else padrao
    except EOFError:
        return padrao


def configurar() -> int:
    print("=" * 62)
    print("  CONFIGURADOR - Sistema Autonomo FIBORANGE")
    print("  (responda ou aperte Enter para usar o padrao)")
    print("=" * 62)
    cfg = _clonar(CONFIG_PADRAO)

    print("\n--- PERFIL E EXECUCAO ---")
    cfg["perfil"] = _perguntar(
        "Perfil de risco (conservador_55, moderado, equilibrado_50, assertivo_45, agressivo, custom)", "equilibrado_50")
    if cfg["perfil"] not in ("conservador_55", "moderado", "equilibrado_50", "assertivo_45", "agressivo", "custom"):
        print(f"[ERRO] Perfil invalido '{cfg['perfil']}'.")
        return 1

    cfg["modo_execucao"] = _perguntar(
        "Modo de execucao (mock, mt5, live, binance, deribit, kraken, currencycom)", "live")
    cfg["fonte_dados"] = _perguntar(
        "Fonte de dados (csv, yahoo, sintetico, ao_vivo, api)", "ao_vivo")
    if cfg["fonte_dados"] == "yahoo":
        cfg["proxy_symbol"] = _perguntar(
            "Simbolo proxy Yahoo (ex.: ^BVSP)", "^BVSP")

    print("\n--- IA SUPERVISORA (API real) ---")
    cfg["ia"]["provedor"] = _perguntar(
        "Provedor (anthropic, openai, openrouter, deepseek, gemini, cohere, nenhum)", "openrouter")
    if cfg["ia"]["provedor"] not in ("anthropic", "openai", "openrouter", "deepseek", "gemini", "cohere", "nenhum"):
        print(f"[ERRO] Provedor invalido '{cfg['ia']['provedor']}'.")
        return 1
    if cfg["ia"]["provedor"] == "nenhum":
        cfg["ia"]["api_key"] = ""
        cfg["ia"]["url"] = ""
    else:
        cfg["ia"]["modelo"] = _perguntar("Modelo", cfg["ia"]["modelo"])
        cfg["ia"]["url"] = _perguntar(
            "URL da API (deixe vazio para padrao do provedor)",
            cfg["ia"].get("url", ""))
        cfg["ia"]["api_key"] = _perguntar(
            f"TOKEN da {cfg['ia']['provedor'].capitalize()} "
            "(deixe vazio se ainda nao tiver)", "")

    print("\n--- RISCO ---")
    try:
        cfg["risco"]["volume"] = int(_perguntar("Volume (contratos)", "1"))
    except ValueError:
        cfg["risco"]["volume"] = 1
    try:
        cfg["risco"]["stop_diario_brl"] = float(
            _perguntar("Stop diario (R$)", "50.0"))
    except ValueError:
        pass
    try:
        cfg["risco"]["meta_diaria_brl"] = float(
            _perguntar("Meta diaria (R$)", "100.0"))
    except ValueError:
        pass

    print("\n--- LOOP VIGILANTE ---")
    try:
        cfg["loop"]["check_segundos"] = max(
            5, int(_perguntar("Verificar a cada (segundos)", "60")))
    except ValueError:
        pass
    cfg["loop"]["horario_inicio"] = _perguntar(
        "Horario de inicio (HH:MM)", "09:30")
    cfg["loop"]["horario_fim"] = _perguntar(
        "Horario de fim (HH:MM)", "16:30")

    salvar_config(cfg)
    print("\nATENCAO: config/auto_trader.json contem seu TOKEN e esta no .gitignore.")
    print("NAO o commite no GitHub. O modelo versionado (sem token) e:")
    print("  config/auto_trader.example.json")
    print("\nPronto! Inicie com:  python auto_trader.py --run")
    print("Teste antes:         python auto_trader.py --selftest")
    return 0


# ---------------------------------------------------------------------------
# 2. CONSULTA A IA SUPERVISORA (API real - Anthropic/OpenAI via stdlib)
# ---------------------------------------------------------------------------
def _montar_prompt(contexto: dict[str, Any]) -> str:
    return (
        "Voce e a IA supervisora de um sistema de trading FIBORANGE no mini-indice "
        "da B3 (WIN). O agente mecanico ja calculou canal, gatilho e gestao de risco. "
        "Sua funcao e decidir o MACRO: autorizar, pausar, vetar direcao ou ajustar volume.\n\n"
        "Contexto atual do mercado e do sistema:\n"
        + json.dumps(contexto, ensure_ascii=False, indent=2)
        + "\n\nResponda APENAS com um JSON valido no formato exato:\n"
        '{"modo": "ativo|pausado|conservador", '
        '"vetar_direcao": ["BUY" ou "SELL" ou []], '
        '"max_trades_dia": <int>, '
        '"fator_volume": <float 0.1-2.0>, '
        '"observacoes": "<justificativa curta>"}\n'
        "Regras: se houver evento de alto impacto, noticia macro relevante ou "
        "volatilidade anormal, use pausado ou conservador. Nunca recomende "
        "aumento de risco em dia de noticia."
    )


def _extrair_json(texto: str) -> dict[str, Any] | None:
    """Extrai o primeiro bloco {...} da resposta da IA."""
    ini, fim = texto.find("{"), texto.rfind("}")
    if ini == -1 or fim == -1:
        return None
    try:
        obj = json.loads(texto[ini:fim + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def consultar_ia(cfg: dict[str, Any], contexto: dict[str, Any]) -> dict[str, Any]:
    """Chama a API da IA com o contexto e devolve as diretivas (ia_supervisor).

    Sem IA/API key configurada, usa o config/ia_supervisor.json manual. O
    resultado final tambem e gravado em config/ia_supervisor.json para que o
    motor/backtest leia (mesmo contrato IA->Agente).
    """
    ia = cfg.get("ia", {})
    provedor = (ia.get("provedor") or "nenhum").strip().lower()
    api_key = _api_key(ia)
    direcao: dict[str, Any] = {}
    if provedor == "nenhum" or not api_key:
        direcao = carregar_diretivas()
    else:
        import urllib.request

        prompt = _montar_prompt(contexto)
        direcao = dict(DIRETIVAS_PADRAO)
        try:
            if provedor == "anthropic":
                body = {
                    "model": ia.get("modelo"),
                    "max_tokens": int(ia.get("max_tokens", 300)),
                    "temperature": float(ia.get("temperatura", 0.2)),
                    "system": "Voce e um gestor de risco de trading algoritmico.",
                    "messages": [{"role": "user", "content": prompt}],
                }
                req = urllib.request.Request(
                    "https://api.anthropic.com/v1/messages",
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                )
                with urllib.request.urlopen(req, timeout=60) as r:
                    resp = json.loads(r.read().decode("utf-8"))
                texto = resp["content"][0]["text"]

            elif provedor == "openrouter":
                base_url = (ia.get("url") or "https://openrouter.ai/api/v1").rstrip("/")
                body = {
                    "model": ia.get("modelo"),
                    "max_tokens": int(ia.get("max_tokens", 300)),
                    "temperature": float(ia.get("temperatura", 0.2)),
                    "messages": [{"role": "user", "content": prompt}],
                }
                req = urllib.request.Request(
                    f"{base_url}/chat/completions",
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "content-type": "application/json",
                    },
                )
                with urllib.request.urlopen(req, timeout=60) as r:
                    resp = json.loads(r.read().decode("utf-8"))
                texto = resp["choices"][0]["message"]["content"]

            elif provedor == "openai":
                base_url = (ia.get("url") or "https://api.openai.com/v1").rstrip("/")
                body = {
                    "model": ia.get("modelo"),
                    "max_tokens": int(ia.get("max_tokens", 300)),
                    "temperature": float(ia.get("temperatura", 0.2)),
                    "messages": [{"role": "user", "content": prompt}],
                }
                req = urllib.request.Request(
                    f"{base_url}/chat/completions",
                    data=json.dumps(body).encode("utf-8"),
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "content-type": "application/json",
                    },
                )
                with urllib.request.urlopen(req, timeout=60) as r:
                    resp = json.loads(r.read().decode("utf-8"))
                texto = resp["choices"][0]["message"]["content"]
            else:
                return carregar_diretivas()

            obj = _extrair_json(texto)
            if obj:
                direcao = {**DIRETIVAS_PADRAO, **obj}
                log("[IA] Diretivas recebidas: "
                    + json.dumps(direcao, ensure_ascii=False))
            else:
                log(f"[IA] Resposta sem JSON valido: {texto[:200]}")
        except Exception as exc:
            log(f"[IA] ERRO ao consultar {provedor}: {exc} (usando diretivas manuais)")
            direcao = carregar_diretivas()

    # grava o resultado no mesmo arquivo que o motor/backtest le (contrato IA->Agente)
    try:
        dir_path = BASE_DIR / "config" / "ia_supervisor.json"
        dir_path.parent.mkdir(parents=True, exist_ok=True)
        dir_path.write_text(json.dumps(direcao, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    except Exception:
        pass
    return direcao


# ---------------------------------------------------------------------------
# 3. FONTE DE DADOS (atualiza candles M15)
# ---------------------------------------------------------------------------
def atualizar_dados(cfg: dict[str, Any]) -> list[Any]:
    """Retorna os candles mais recentes (CSV, Yahoo ao vivo ou sintetico)."""
    fonte = cfg.get("fonte_dados", "csv")

    if fonte == "yahoo":
        try:
            from baixar_dados_yahoo import baixar  # noqa: F401
            import csv as _csv

            symbol = cfg.get("proxy_symbol", "^BVSP")
            candles = baixar(symbol, "15m", "5d")
            if candles:
                csv_path = BASE_DIR / str(
                    cfg.get("csv_path", "data/WIN$N_M15.csv"))
                csv_path.parent.mkdir(parents=True, exist_ok=True)
                with open(csv_path, "w", newline="", encoding="utf-8") as f:
                    w = _csv.DictWriter(
                        f, fieldnames=["time", "open", "high", "low", "close", "volume"])
                    w.writeheader()
                    w.writerows(candles)
                log(f"[DADOS] Baixados {len(candles)} candles de {symbol} "
                    f"(ultimo: {candles[-1]['time']})")
        except Exception as exc:
            log(f"[DADOS] Yahoo indisponivel ({exc}); usando CSV/sintetico.")

    try:
        return _load_or_generate()
    except Exception as exc:
        log(f"[DADOS] ERRO ao carregar dados: {exc}")
        return []


# ---------------------------------------------------------------------------
# 4. DETECCAO DE SINAL (mesmas camadas do motor FIBORANGE)
# ---------------------------------------------------------------------------
def detectar_sinal(cfg: dict[str, Any], candles: list[Any],
                   symbol: str = "WIN$N") -> dict[str, Any] | None:
    """Verifica o ultimo candle fechado para `symbol`: sessao, volatilidade,
    blackout, score, tendencia. Retorna o sinal (lado, preco, canal, score)
    ou um dict com 'skip' quando bloqueado."""
    cfg_agent = perfil(cfg.get("perfil", "equilibrado_50"))
    n = len(candles)
    if n < cfg_agent.lookback + 2:
        return None

    c = candles[-1]  # candle mais recente (fechado)
    from datetime import datetime as _dt

    try:
        t = _dt.strptime(c.time, "%Y-%m-%d %H:%M")
    except Exception:
        return None

    # 0) fim de semana / feriado B3
    if t.weekday() >= 5:
        return {"skip": "fim_semana", "desc": "fim de semana", "symbol": symbol}
    if eh_feriado(t.strftime("%Y-%m-%d")):
        return {"skip": "feriado", "desc": "feriado/sem pregão B3", "symbol": symbol}

    # 1) sessao B3
    ok, desc = hora_ok(t.strftime("%H:%M"))
    if not ok:
        return {"skip": "sessao", "desc": desc, "symbol": symbol}

    # 2) canal (janela anterior ao candle atual)
    window = candles[-cfg_agent.lookback - 1:-1]
    high = max(x.high for x in window)
    low = min(x.low for x in window)
    size = high - low
    if size < cfg_agent.atr_min or size > cfg_agent.atr_max:
        return {"skip": "volatilidade",
                "desc": f"canal {size:.0f} pts fora de [{cfg_agent.atr_min}, {cfg_agent.atr_max}]",
                "symbol": symbol}

    # 3) blackout de eventos (inclui pré-evento)
    if cfg_agent.blackout_horas > 0 or cfg_agent.blackout_pre_horas > 0:
        ev = em_blackout(t, load_eventos(), cfg_agent.blackout_horas,
                         cfg_agent.blackout_pre_horas)
        if ev:
            return {"skip": "blackout", "desc": ev, "symbol": symbol}

    # 4) rompimento + score
    side = "BUY" if c.close > high else "SELL" if c.close < low else None
    if side is None:
        return {"skip": "score", "desc": "sem rompimento do canal", "symbol": symbol}
    sc = score_gatilho(c, size)
    if sc < cfg_agent.min_score:
        return {"skip": "score", "desc": f"score {sc:.2f} < {cfg_agent.min_score}",
                "symbol": symbol}

    # 5) tendencia do dia (filtro)
    if cfg_agent.filtro_tendencia:
        media = sum(x.close for x in window) / len(window)
        if side == "BUY" and c.close <= media:
            return {"skip": "tendencia", "desc": "rompimento contra a tendencia",
                    "symbol": symbol}
        if side == "SELL" and c.close >= media:
            return {"skip": "tendencia", "desc": "rompimento contra a tendencia",
                    "symbol": symbol}

    # R = risco do trade (capado pelo orcamento diario)
    lim = limites_simbolo(cfg, symbol)
    vol = max(1, int(lim["volume"]))
    R = min(cfg_agent.stop_pct * size, cfg_agent.stop_diario / vol)
    stop = c.close - R if side == "BUY" else c.close + R
    t1 = c.close + cfg_agent.fib_alvo * R if side == "BUY" else c.close - cfg_agent.fib_alvo * R
    return {
        "symbol": symbol,
        "gatilho": c.time,
        "lado": side,
        "preco": c.close,
        "canal": round(size, 1),
        "score": round(sc, 3),
        "R": round(R, 1),
        "stop": round(stop, 1),
        "alvo1": round(t1, 1),
        "perfil": cfg.get("perfil"),
    }


# ---------------------------------------------------------------------------
# 5. EXECUCAO (mock/demo) + GESTAO DE POSICAO
# ---------------------------------------------------------------------------
def abrir_posicao(cfg: dict[str, Any], sinal: dict[str, Any],
                  diretivas: dict[str, Any]) -> bool:
    symbol = sinal.get("symbol", "WIN$N")
    lim = limites_simbolo(cfg, symbol)
    vol = max(1, int(lim["volume"]))
    try:
        vol = max(1, int(vol * float(diretivas.get("fator_volume", 1.0))))
    except Exception:
        pass
    resp = _t_send_order({
        "side": sinal["lado"],
        "volume": vol,
        "sl": sinal["stop"],
        "tp": sinal["alvo1"],
    })
    if isinstance(resp, dict) and resp.get("retcode") == 10009:
        log(f"[EXEC] {resp['side']} {resp['volume']}x {symbol} @ {resp['filled_price']} "
            f"(sl {resp['sl']}, tp {resp['tp']}, ticket {resp['ticket']})")
        memo("entrada", {
            "symbol": symbol,
            "gatilho": sinal["gatilho"], "lado": sinal["lado"],
            "preco": resp["filled_price"], "score": sinal.get("score"),
            "canal": sinal.get("canal"), "stop": resp.get("sl"),
            "tp": resp.get("tp"), "fonte": "auto_trader",
        }, diretivas)
        return True
    log(f"[EXEC] Falha ao abrir posicao: {resp}")
    return False


def gerenciar_posicao(cfg: dict[str, Any], candles: list[Any],
                      diretivas: dict[str, Any],
                      estado: dict[str, Any]) -> None:
    """Verifica posicoes abertas no mock: stop/alvo/fim de dia."""
    positions = _t_get_positions({})
    if not positions:
        return

    from datetime import datetime as _dt
    ultimo = candles[-1]
    try:
        hhmm = _dt.strptime(ultimo.time, "%Y-%m-%d %H:%M").strftime("%H:%M")
    except Exception:
        hhmm = "99:99"

    for p in list(positions):
        lado = p.get("side")
        entry = float(p.get("entry", 0))
        sl = p.get("sl")
        tp = p.get("tp")
        fechar = None
        motivo = None

        # fim de dia / fecho de sessao (sai ate 17:00)
        if hhmm >= FECHO_SESSAO:
            fechar, motivo = ultimo.close, "fim_de_dia"

        if fechar is None and sl is not None:
            if lado == "BUY" and ultimo.low <= float(sl):
                fechar, motivo = float(sl), "stop"
            if lado == "SELL" and ultimo.high >= float(sl):
                fechar, motivo = float(sl), "stop"
        if fechar is None and tp is not None:
            if lado == "BUY" and ultimo.high >= float(tp):
                fechar, motivo = float(tp), "alvo"
            if lado == "SELL" and ultimo.low <= float(tp):
                fechar, motivo = float(tp), "alvo"

        # --- proteção progressiva (espelha o motor): BE -> trailing -> protetor ---
        if fechar is None and sl is not None and lado in ("BUY", "SELL"):
            cfg_agent = perfil(cfg.get("perfil", "equilibrado_50"))
            r_map = estado.setdefault("r_por_ticket", {})
            tk = str(p.get("ticket"))
            R = r_map.get(tk)
            if not R:
                R = abs(entry - float(sl))
                r_map[tk] = R
            if R > 0:
                mfe = 0.0
                for k in candles:
                    if k.time < str(p.get("opened_at", "")):
                        continue
                    mfe = max(mfe, (k.high - entry) if lado == "BUY" else (entry - k.low))
                favor = (ultimo.high - entry) if lado == "BUY" else (entry - ultimo.low)
                fech = (ultimo.close - entry) if lado == "BUY" else (entry - ultimo.close)
                novo_sl = float(sl)
                if favor >= cfg_agent.partial_at * R:
                    be = (entry + cfg_agent.be_buffer * R if lado == "BUY"
                          else entry - cfg_agent.be_buffer * R)
                    novo_sl = max(novo_sl, be) if lado == "BUY" else min(novo_sl, be)
                if fech >= cfg_agent.trail_at * R:
                    tr = (ultimo.close - cfg_agent.trail_dist * R if lado == "BUY"
                          else ultimo.close + cfg_agent.trail_dist * R)
                    novo_sl = max(novo_sl, tr) if lado == "BUY" else min(novo_sl, tr)
                if round(novo_sl, 1) != round(float(sl), 1):
                    resp = _t_modify_position({"ticket": p.get("ticket"),
                                               "sl": round(novo_sl, 1)})
                    if isinstance(resp, dict) and resp.get("status") == "modified":
                        log(f"[PROTECAO] ticket {p.get('ticket')} SL {float(sl):.1f} -> "
                            f"{novo_sl:.1f} (R={R:.0f})")
                        memo("ajuste", {"ticket": p.get("ticket"),
                                        "sl": round(novo_sl, 1),
                                        "symbol": p.get("symbol", "WIN$N")}, diretivas)
                    else:
                        log(f"[PROTECAO] erro ao ajustar {p.get('ticket')}: {resp}")
                # protetor: já esteve +protetor_at e voltou a +protetor_saida -> sai
                if mfe >= cfg_agent.protetor_at * R and fech <= cfg_agent.protetor_saida * R:
                    fechar, motivo = ultimo.close, "protetor"

        if fechar is not None:
            resp = _t_close_position({"ticket": p.get("ticket")})
            if isinstance(resp, dict) and resp.get("closed_price") is not None:
                pts = float(resp.get("pl_points", 0))
                brl = float(resp.get("pl_brl", 0))
                symbol = p.get("symbol", "WIN$N")
                # atualizar P&L acumulado do dia e por símbolo
                estado["pnl_hoje_pts"] = estado.get("pnl_hoje_pts", 0.0) + pts
                estado.setdefault("pnl_brl_por_simbolo", {})[symbol] = \
                    (estado.get("pnl_brl_por_simbolo", {}) or {}).get(symbol, 0.0) + brl
                estado.setdefault("pnl_pts_por_simbolo", {})[symbol] = \
                    (estado.get("pnl_pts_por_simbolo", {}) or {}).get(symbol, 0.0) + pts
                estado["trades_hoje"] = estado.get("trades_hoje", 0) + 1
                log(f"[FECHO] ticket {p.get('ticket')} {motivo} | "
                    f"{pts:+.1f} pts (R$ {brl:+.2f}) | saldo R$ {resp.get('balance')}")
                # também atualizar trades_por_simbolo
                estado.setdefault("trades_por_simbolo", {})[symbol] = \
                    (estado.get("trades_por_simbolo", {}) or {}).get(symbol, 0) + 1
                memo("saida", {"ticket": p.get("ticket"), "motivo": motivo,
                               "symbol": symbol,
                               "pts": pts, "brl": brl}, diretivas)
                estado.setdefault("r_por_ticket", {}).pop(str(p.get("ticket")), None)
            else:
                log(f"[FECHO] erro ao fechar {p.get('ticket')}: {resp}")


# ---------------------------------------------------------------------------
# 6. VIGILANTE DE PREGAO (--run): loop de supervisionamento
# ---------------------------------------------------------------------------
def _respeitar_diretivas(dirs: dict[str, Any], sinal: dict[str, Any],
                         estado: dict[str, Any]) -> bool:
    """Filtra a entrada seguindo as diretivas da IA (modo/veto/limite de trades)."""
    if dirs.get("modo") == "pausado":
        log("[IA] Modo pausado. Sem entrada neste ciclo.")
        return False
    lado = sinal.get("lado")
    if lado in dirs.get("vetar_direcao", []):
        log(f"[IA] Direcao {lado} vetada pela IA. Sem entrada.")
        return False
    max_trades = int(dirs.get("max_trades_dia", 99))
    if estado.get("trades_hoje", 0) >= max_trades:
        log(f"[IA] Limite de {max_trades} trade(s)/dia atingido. Sem entrada.")
        return False
    return True


def _ciclo(cfg: dict[str, Any], estado: dict[str, Any]) -> None:
    """Executa um ciclo completo de vigilancia: dados, sinal, IA, execucao."""
    candles = atualizar_dados(cfg)
    if not candles:
        log("[VIGILANTE] Sem dados para analisar.")
        return
    fresco, motivo = validar_frescor(cfg, candles)
    if not fresco:
        log(f"[SEGURANCA] Ciclo bloqueado: {motivo}")
        return
    diretivas = carregar_diretivas()

    # 1) gerencia posicao ja aberta (mesmo sem sinal novo)
    gerenciar_posicao(cfg, candles, diretivas, estado)

    # 2) circuit breakers diarios (meta/stop) - respeitando risk_mode
    for symbol in simbolos_ativos(cfg):
        bloqueado, motivo = verificar_limites(cfg, estado, symbol)
        if bloqueado:
            log(f"[VIGILANTE] {motivo} ({symbol}). Sem novas entradas neste símbolo.")
            continue
        # 3) detecta sinal no ultimo candle fechado
        sinal = detectar_sinal(cfg, candles, symbol)
        if sinal is None:
            continue
        if "skip" in sinal:
            estado["ultimo_sinal"] = {"ts": datetime.now().strftime("%H:%M"),
                                      "skip": sinal.get("skip"),
                                      "desc": sinal.get("desc"),
                                      "symbol": symbol}
            log(f"[VIGILANTE] Filtro '{sinal.get('skip')}' ({symbol}): {sinal.get('desc')}")
            continue
        estado["ultimo_sinal"] = sinal

        # 4) se ja existe posicao neste simbolo, aguarda o fechamento
        abertas = _t_get_positions({})
        if any(p.get("symbol") == symbol for p in abertas):
            log(f"[VIGILANTE] Ja existe posicao aberta em {symbol}. Aguardando fechamento.")
            continue

        # 5) consulta IA e respeita as diretivas
        contexto = {
            "perfil": cfg.get("perfil"), "fonte_dados": cfg.get("fonte_dados"),
            "risk_mode": cfg.get("risco", {}).get("risk_mode", "isolated"),
            "sinal": sinal, "pnl_hoje_pts": estado.get("pnl_hoje_pts", 0.0),
            "pnl_brl": pnl_brl_total(estado),
            "pnl_brl_simbolo": pnl_brl_simbolo(estado, symbol),
            "trades_hoje": estado.get("trades_hoje", 0),
            "trades_simbolo": (estado.get("trades_por_simbolo", {}) or {}).get(symbol),
        }
        dirs = consultar_ia(cfg, contexto)
        if not _respeitar_diretivas(dirs, sinal, estado):
            continue

        # 6) abre a posicao no mock
        if abrir_posicao(cfg, sinal, dirs):
            log(f"[VIGILANTE] Posicao aberta: {symbol} {sinal['lado']} @ {sinal['preco']} | "
                f"score {sinal.get('score')} | R {sinal.get('R')} pts")


def run_vigilante() -> int:
    """Loop vigilante: opera sozinho dentro da janela e dias configurados."""
    cfg = carregar_config()
    usar_lock = bool(cfg.get("seguranca", {}).get("lock_instancia", True))
    if usar_lock and not _adquirir_lock():
        log("[SEGURANCA] Ja existe outro vigilante em execucao (lock ativo).")
        return 1
    try:
        if STOP_FLAG.exists():
            try:
                STOP_FLAG.unlink()
            except Exception:
                pass

        estado = carregar_estado()
        if not estado.get("iniciado_em"):
            estado["iniciado_em"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        loop = cfg.get("loop", {})
        dias = loop.get("dias_semana", [0, 1, 2, 3, 4])
        ini = loop.get("horario_inicio", "09:30")
        fim = loop.get("horario_fim", "16:30")
        seg = max(1, int(loop.get("check_segundos", 60)))

        log("[VIGILANTE] Iniciado. Pressione Ctrl+C para encerrar com seguranca.")
        log(f"[VIGILANTE] Janela {ini}-{fim} | dias {dias} | check {seg}s | "
            f"perfil {cfg.get('perfil')} | fonte {cfg.get('fonte_dados')}")

        while not STOP_FLAG.exists():
            try:
                agora = datetime.now()
                if agora.weekday() not in dias:
                    log(f"[VIGILANTE] Fora dos dias de operacao "
                        f"(weekday {agora.weekday()}). Aguardando 60s.")
                    time.sleep(60)
                    continue
                if eh_feriado(agora.strftime("%Y-%m-%d")):
                    log("[VIGILANTE] Feriado/sem pregao B3. Aguardando 60s.")
                    time.sleep(60)
                    continue
                hhmm = agora.strftime("%H:%M")
                if not (ini <= hhmm <= fim):
                    log(f"[VIGILANTE] Fora da janela {ini}-{fim} (agora {hhmm}). "
                        f"Aguardando 60s.")
                    time.sleep(60)
                    continue

                _ciclo(cfg, estado)
                estado["ultimo_check"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                salvar_estado(estado)
            except KeyboardInterrupt:
                log("[VIGILANTE] Interrompido pelo usuario (Ctrl+C). "
                    "Encerrando com seguranca.")
                break
            except Exception as exc:
                log(f"[VIGILANTE] ERRO no ciclo: {exc}")
            time.sleep(seg)

        log("[VIGILANTE] Encerrado.")
        return 0
    finally:
        if usar_lock:
            _liberar_lock()


# ---------------------------------------------------------------------------
# 7. STATUS (--status) / 8. STOP (--stop) / 9. SELFTEST (--selftest)
# ---------------------------------------------------------------------------
def status() -> int:
    print("=== STATUS - Sistema Autonomo FIBORANGE ===")
    cfg = carregar_config()
    print("Perfil:", cfg.get("perfil"))
    print("Modo execucao:", cfg.get("modo_execucao"),
          "| Fonte dados:", cfg.get("fonte_dados"))
    print("Símbolos ativos:", simbolos_ativos(cfg))
    print("Risk mode:", cfg.get("risco", {}).get("risk_mode", "isolated"))
    ia = cfg.get("ia", {})
    print("IA:", ia.get("provedor"), ia.get("modelo"),
          "| token:", "CONFIGURADO" if _api_key(ia) else "NAO configurado")
    seguranca = cfg.get("seguranca", {})
    print("Seguranca:", seguranca)
    loop = cfg.get("loop", {})
    print("Janela:", loop.get("horario_inicio"), "-", loop.get("horario_fim"),
          "| check:", loop.get("check_segundos"), "s | dias:", loop.get("dias_semana"))
    r = cfg.get("risco", {})
    print("Risco global: vol", r.get("volume"), "| stop diario R$", r.get("stop_diario_brl"),
          "| meta R$", r.get("meta_diaria_brl"))
    print("Risco por símbolo:", r.get("symbols", {}))

    est = carregar_estado()
    pnl_pts = est.get("pnl_hoje_pts", 0.0)
    print("\nEstado:")
    print("  iniciado_em:", est.get("iniciado_em"))
    print("  ultimo_check:", est.get("ultimo_check"))
    print(f"  PnL hoje: {pnl_pts:+.1f} pts (R$ {pnl_pts * TICK_VALUE:+.2f})")
    for sym, brl in (est.get("pnl_brl_por_simbolo") or {}).items():
        print(f"    {sym}: R$ {brl:+.2f}")
    print("  trades hoje:", est.get("trades_hoje"))
    for sym, n in (est.get("trades_por_simbolo") or {}).items():
        print(f"    {sym}: {n}")
    print("  ultimo_sinal:", est.get("ultimo_sinal"))
    print("\nDiretivas IA atuais:", carregar_diretivas())
    pos = _t_get_positions({})
    print("\nPosicoes abertas:", len(pos))
    for p in pos:
        print("  ", p)
    print("\nConta mock:", _t_get_account_info({}))
    return 0


def para() -> int:
    STOP_FLAG.parent.mkdir(parents=True, exist_ok=True)
    STOP_FLAG.write_text(datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                         encoding="utf-8")
    print("[OK] Flag de parada criada em", STOP_FLAG,
          "- o vigilante para no proximo ciclo.")
    return 0


def selftest() -> int:
    print("=== SELFTEST - Sistema Autonomo FIBORANGE ===")
    cfg = carregar_config()
    print("[1] Config carregada. Perfil:", cfg.get("perfil"))
    print("    Símbolos:", simbolos_ativos(cfg))
    print("    Risk mode:", cfg.get("risco", {}).get("risk_mode", "isolated"))

    try:
        import mock_fiborange_mcp, agent_fiborange, ia_supervisor  # noqa: F401
        print("[2] Import de modulos (mock, agent, ia_supervisor) OK.")
    except Exception as exc:
        print("[2] ERRO ao importar modulos:", exc)
        return 1

    candles = _load_or_generate()
    print(f"[3] Dados carregados: {len(candles)} candles "
          f"(ultimo: {candles[-1].time})")
    fresco, motivo = validar_frescor(cfg, candles)
    print(f"    Frescor dos dados: {'OK' if fresco else 'BLOQUEADO'} ({motivo})")

    # Teste detectar_sinal para cada simbolo
    for sym in simbolos_ativos(cfg):
        sinal = detectar_sinal(cfg, candles, sym)
        print(f"[4] detectar_sinal({sym}) -> {sinal}")

    api = _api_key(cfg.get("ia", {}))
    if api:
        print("[5] API key presente. Fazendo 1 chamada de teste a IA...")
        resposta = consultar_ia(cfg, {"selftest": True, "sinal": sinal})
        print("    Diretivas da IA:", resposta)
    else:
        print("[5] Sem API key (provavel '---nenhum' ou '').")
        print("    Pulando chamada a IA (ok). Use --setup para configurar o token.")

    print("\n[OK] Selftest concluido.")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    args = sys.argv[1:]
    if "--setup" in args:
        return configurar()
    if "--run" in args:
        return run_vigilante()
    if "--status" in args:
        return status()
    if "--stop" in args:
        return para()
    if "--selftest" in args:
        return selftest()
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())