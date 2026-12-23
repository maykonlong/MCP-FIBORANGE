#!/usr/bin/env python3
"""
mock_fiborange_mcp.py — Servidor MCP simulado (mock) para testar o agente
FIBORANGE **sem MT5, sem token e sem dependências externas**.

Implementa o protocolo MCP (stdio, JSON-RPC 2.0) com a biblioteca padrão —
ideal para máquinas com política de Controle de Aplicativo que bloqueia
pacotes com DLLs compiladas (ex.: pydantic_core/fastmcp).

Tools simuladas:
  - get_candles(symbol, timeframe, count)  → candles M15 do WIN$N (sintéticos ou CSV)
  - get_account_info()                     → conta demo simulada (saldo BRL)
  - get_positions() / send_order() / modify_position() / close_position()
  - calculate_fiborange_channel(...)         → Canal de Referência (CR), Zona Neutra (ZN),
    níveis de Fibonacci 0/50/100/200% e verificação de gatilho (fechamento fora do CR)

Uso:
  python mock_fiborange_mcp.py              # roda como servidor MCP (stdio, para o Cline)
  python mock_fiborange_mcp.py --selftest   # teste rápido sem MCP (valida as funções)
  python mock_fiborange_mcp.py --client     # teste end-to-end do protocolo (subprocess)

Dados: se existir data/WIN$N_M15.csv (exportado do MT5/TradingView), é usado;
caso contrário, gera dados sintéticos determinísticos (seed fixa).
"""

from __future__ import annotations

import csv
import json
import os
import random
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_CSV = Path(os.environ.get("MOCK_DATA_CSV", BASE_DIR / "data" / "WIN$N_M15.csv"))


def _data_csv_path() -> Path:
    """Resolve o CSV de dados em tempo de execução (respeita MOCK_DATA_CSV)."""
    return Path(os.environ.get("MOCK_DATA_CSV", DATA_CSV))
SYMBOL = "WIN$N"
POINT = 5.0            # 1 ponto do WIN = R$ 0,20 por minicontrato; tick de 5 pts
TICK_VALUE = 0.20      # R$ por ponto no minicontrato (WIN)
INITIAL_BALANCE = 100_000.0

# ---------------------------------------------------------------------------
# Modelo de dados
# ---------------------------------------------------------------------------
@dataclass
class Candle:
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass
class Position:
    ticket: int
    symbol: str
    side: str          # "BUY" | "SELL"
    volume: int
    entry: float
    sl: float | None
    tp: float | None
    opened_at: str
    be_moved: bool = False


@dataclass
class SimState:
    candles: list[Candle] = field(default_factory=list)
    positions: list[Position] = field(default_factory=list)
    balance: float = INITIAL_BALANCE
    next_ticket: int = 1000


STATE = SimState()


# ---------------------------------------------------------------------------
# Geração de dados sintéticos (determinística) ou carga de CSV
# ---------------------------------------------------------------------------
def _generate_synthetic(n: int = 600) -> list[Candle]:
    """Random walk geométrico com tendência/ondulação — lembra o WIN no M15."""
    rng = random.Random(42)
    price = 130_000.0
    start = datetime(2026, 11, 20, 9, 0)
    candles: list[Candle] = []
    trend = 0.0
    for i in range(n):
        # regime: alterna tendência de vez em quando (mais realista p/ canais)
        if i % 40 == 0:
            trend = rng.uniform(-8, 8)
        drift = trend + rng.gauss(0, 25)
        open_ = price
        close = max(100_000.0, price + drift)
        wick = abs(rng.gauss(0, 18)) + 5
        high = max(open_, close) + wick
        low = min(open_, close) - wick
        volume = int(rng.uniform(800, 4000))
        t = start + timedelta(minutes=15 * i)
        candles.append(Candle(t.strftime("%Y-%m-%d %H:%M"), open_, high, low, close, volume))
        price = close
    return candles


def _load_or_generate() -> list[Candle]:
    data_csv = _data_csv_path()
    if data_csv.exists():
        by_time: dict[str, Candle] = {}
        with open(data_csv, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                # aceita CSV estilo MT5 (<DATE>,<TIME>,...) ou simples (time,open,...)
                get = lambda k: (row.get(k) or row.get(k.lower())
                                 or row.get(f"<{k.upper()}>") or "0")
                t = (row.get("time") or row.get("Time")
                     or f"{get('DATE')} {get('TIME')}".strip()).strip()
                try:
                    o, h, l, c = (float(get("OPEN")), float(get("HIGH")),
                                  float(get("LOW")), float(get("CLOSE")))
                    v = int(float(get("TICKVOL") or get("VOLUME") or 0))
                except (TypeError, ValueError):
                    continue
                if not t or h < l or c <= 0 or o <= 0:
                    continue
                by_time[t] = Candle(t, o, h, l, c, v)
        if by_time:
            return [by_time[t] for t in sorted(by_time)]
    return _generate_synthetic()


def _ensure_data() -> list[Candle]:
    if not STATE.candles:
        STATE.candles = _load_or_generate()
    return STATE.candles


# ---------------------------------------------------------------------------
# Lógica FIBORANGE (simplificada, para validação do agente)
# ---------------------------------------------------------------------------
def calculate_channel(lookback: int = 20) -> dict[str, Any]:
    """
    Calcula o Canal de Referência (CR) sobre os últimos `lookback` candles:

      - CR topo (100%) = maior high do período
      - CR base (0%)   = menor low do período
      - Zona Neutra (ZN) = faixa entre 0% e 50% da extensão
      - Nível 200% = projeção além do canal (alvo de expansão)
      - Gatilho: candle fechou FORA do CR (acima do topo → compra;
        abaixo da base → venda)
    """
    candles = _ensure_data()
    window = candles[-lookback:]
    high = max(c.high for c in window)
    low = min(c.low for c in window)
    size = high - low
    last = candles[-1]

    def lvl(pct: float) -> float:
        return low + size * pct

    signal = "NEUTRO"
    if last.close > high:
        signal = "COMPRA (fechamento acima do CR)"
    elif last.close < low:
        signal = "VENDA (fechamento abaixo do CR)"

    buy = signal.startswith("COMPRA")
    sell = signal.startswith("VENDA")

    return {
        "symbol": SYMBOL,
        "lookback": lookback,
        "period_start": window[0].time,
        "period_end": window[-1].time,
        "cr_top_100": round(high, 1),
        "cr_base_0": round(low, 1),
        "zn_50": round(lvl(0.50), 1),
        "proj_200": round(lvl(2.00), 1),
        "canal_tamanho_pts": round(size, 1),
        "ultimo_candle": {
            "time": last.time, "close": last.close,
            "high": last.high, "low": last.low,
        },
        "gatilho": signal,
        "stop_sugerido": (round(low, 1) if buy else round(high, 1) if sell else None),
        "alvo_1_100": (
            round(last.close + size, 1) if buy
            else round(last.close - size, 1) if sell else None
        ),
        "be_trigger_50": (
            round(last.close + size * 0.5, 1) if buy
            else round(last.close - size * 0.5, 1) if sell else None
        ),
    }


def _last_price() -> float:
    return _ensure_data()[-1].close


# ---------------------------------------------------------------------------
# Tools MCP (handlers)
# ---------------------------------------------------------------------------
def _t_get_candles(args: dict[str, Any]) -> Any:
    candles = _ensure_data()
    symbol = args.get("symbol", SYMBOL)
    timeframe = args.get("timeframe", "M15")
    count = int(args.get("count", 50))
    if symbol != SYMBOL:
        return {"error": f"Símbolo não disponível no mock (use {SYMBOL})"}
    if timeframe != "M15":
        return {"error": "Mock suporta apenas timeframe M15"}
    tail = candles[-count:]
    return {
        "symbol": symbol, "timeframe": timeframe, "count": len(tail),
        "candles": [c.__dict__ for c in tail],
    }


def _t_get_account_info(args: dict[str, Any]) -> Any:
    _ensure_data()
    return {
        "login": "MOCK-DEMO", "server": "mock", "currency": "BRL",
        "balance": round(STATE.balance, 2),
        "equity": round(STATE.balance, 2),
        "open_positions": len(STATE.positions),
    }


def _t_get_positions(args: dict[str, Any]) -> Any:
    return [p.__dict__ for p in STATE.positions]


def _t_send_order(args: dict[str, Any]) -> Any:
    candles = _ensure_data()
    symbol = args.get("symbol", SYMBOL)
    side = str(args.get("side", "BUY")).upper()
    volume = int(args.get("volume", 1))
    sl = args.get("sl")
    tp = args.get("tp")
    if symbol != SYMBOL:
        return {"error": f"Símbolo não disponível no mock (use {SYMBOL})"}
    if side not in ("BUY", "SELL"):
        return {"error": "side deve ser BUY ou SELL"}
    if volume < 1:
        return {"error": "volume deve ser >= 1"}
    price = _last_price()
    # slippage simulado de 1 tick
    fill = price + (5 if side == "BUY" else -5)
    STATE.next_ticket += 1
    pos = Position(
        ticket=STATE.next_ticket, symbol=symbol, side=side, volume=volume,
        entry=fill, sl=sl, tp=tp, opened_at=candles[-1].time,
    )
    STATE.positions.append(pos)
    return {"retcode": 10009, "ticket": pos.ticket, "filled_price": fill,
            "side": side, "volume": volume, "sl": sl, "tp": tp,
            "comment": "ORDEM MOCK EXECUTADA"}


def _t_close_position(args: dict[str, Any]) -> Any:
    ticket = int(args.get("ticket", 0))
    for i, p in enumerate(STATE.positions):
        if p.ticket == ticket:
            price = _last_price()
            diff = (price - p.entry) if p.side == "BUY" else (p.entry - price)
            pl_brl = diff * p.volume * TICK_VALUE
            STATE.balance += pl_brl
            STATE.positions.pop(i)
            return {"ticket": ticket, "closed_price": price,
                    "pl_points": round(diff, 1), "pl_brl": round(pl_brl, 2),
                    "balance": round(STATE.balance, 2)}
    return {"error": f"Ticket {ticket} não encontrado"}


def _t_modify_position(args: dict[str, Any]) -> Any:
    ticket = int(args.get("ticket", 0))
    for p in STATE.positions:
        if p.ticket == ticket:
            if args.get("sl") is not None:
                p.sl = float(args["sl"])
            if args.get("tp") is not None:
                p.tp = float(args["tp"])
            return {"ticket": ticket, "sl": p.sl, "tp": p.tp, "status": "modified"}
    return {"error": f"Ticket {ticket} não encontrado"}


def _t_calculate_fiborange_channel(args: dict[str, Any]) -> Any:
    return calculate_channel(int(args.get("lookback", 20)))


def _t_reset_simulation(args: dict[str, Any]) -> Any:
    STATE.positions.clear()
    STATE.balance = INITIAL_BALANCE
    return {"status": "reset", "balance": STATE.balance}


_STR = {"type": "string"}
_NUM = {"type": "number"}

TOOLS: dict[str, dict[str, Any]] = {
    "get_candles": {
        "description": "Retorna os últimos candles do símbolo simulado (ex.: WIN$N).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {**_STR, "description": "Símbolo (padrão WIN$N)"},
                "timeframe": {**_STR, "description": "Timeframe (padrão M15)"},
                "count": {**_NUM, "description": "Quantidade de candles (padrão 50)"},
            },
        },
        "handler": _t_get_candles,
    },
    "get_account_info": {
        "description": "Conta demo simulada: saldo, patrimônio e posições abertas.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _t_get_account_info,
    },
    "get_positions": {
        "description": "Lista as posições abertas na simulação.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _t_get_positions,
    },
    "send_order": {
        "description": "Envia uma ordem simulada a mercado (BUY/SELL) no WIN$N.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "symbol": {**_STR, "description": "Símbolo (padrão WIN$N)"},
                "side": {**_STR, "description": "BUY ou SELL"},
                "volume": {**_NUM, "description": "Minicontratos (padrão 1)"},
                "sl": {**_NUM, "description": "Stop Loss (preço)"},
                "tp": {**_NUM, "description": "Take Profit (preço)"},
            },
        },
        "handler": _t_send_order,
    },
    "close_position": {
        "description": "Fecha a posição simulada pelo ticket e realiza o P/L no saldo.",
        "inputSchema": {
            "type": "object",
            "properties": {"ticket": {**_NUM, "description": "Ticket da posição"}},
        },
        "handler": _t_close_position,
    },
    "modify_position": {
        "description": "Altera SL/TP de uma posição simulada aberta (BE/trailing).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket": {**_NUM, "description": "Ticket da posição"},
                "sl": {**_NUM, "description": "Novo Stop Loss (preço)"},
                "tp": {**_NUM, "description": "Novo Take Profit (preço)"},
            },
            "required": ["ticket"],
        },
        "handler": _t_modify_position,
    },
    "calculate_fiborange_channel": {
        "description": "Calcula CR, ZN, Fibonacci 0/50/100/200% e o gatilho FIBORANGE.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lookback": {**_NUM, "description": "Candles do canal (padrão 20)"},
            },
        },
        "handler": _t_calculate_fiborange_channel,
    },
    "reset_simulation": {
        "description": "Zera posições e volta o saldo ao valor inicial.",
        "inputSchema": {"type": "object", "properties": {}},
        "handler": _t_reset_simulation,
    },
}


# ---------------------------------------------------------------------------
# Servidor MCP (stdio, JSON-RPC 2.0 — protocolo padrão MCP)
# ---------------------------------------------------------------------------
def _handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    """Processa uma requisição JSON-RPC e devolve a resposta (None para notify)."""
    method = req.get("method", "")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mt5-mock-fiborange", "version": "1.0.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "tools": [
                    {"name": name, "description": t["description"],
                     "inputSchema": t["inputSchema"]}
                    for name, t in TOOLS.items()
                ]
            },
        }
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        tool = TOOLS.get(name)
        if tool is None:
            return {"jsonrpc": "2.0", "id": req_id, "result": {
                "content": [{"type": "text", "text": f"Tool desconhecida: {name}"}],
                "isError": True}}
        try:
            result = tool["handler"](args)
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "result": {
                "content": [{"type": "text", "text": f"Erro: {exc}"}],
                "isError": True}}
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "content": [{"type": "text",
                         "text": json.dumps(result, ensure_ascii=False)}],
            "isError": False}}
    if req_id is not None:
        return {"jsonrpc": "2.0", "id": req_id, "error": {
            "code": -32601, "message": f"Método não encontrado: {method}"}}
    return None


def run_server() -> None:
    """Loop principal: lê JSON-RPC do stdin e responde no stdout (MCP stdio)."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = _handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


# ---------------------------------------------------------------------------
# Testes
# ---------------------------------------------------------------------------
def _selftest() -> int:
    print("=== SELFTEST — mock FIBORANGE ===")
    candles = _ensure_data()
    print(f"Candles carregados: {len(candles)} (último: {candles[-1].time})")
    ch = calculate_channel(20)
    print("\nCanal de Referência (FIBORANGE):")
    for k, v in ch.items():
        print(f"  {k}: {v}")
    print("\nÚltimo preço:", _last_price())
    print("\n[OK] Selftest concluído — use --client para testar o protocolo MCP.")
    return 0


def _client_test() -> int:
    """Teste end-to-end: conversa com o próprio servidor via subprocess (protocolo real)."""
    script = str(Path(__file__).resolve())
    proc = subprocess.Popen(
        [sys.executable, script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
    )

    def rpc(method: str, params: dict | None = None, req_id: int = 0) -> dict:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        resp = json.loads(proc.stdout.readline())
        assert resp.get("id") == req_id, f"id divergente: {resp}"
        return resp

    def notify(method: str) -> None:
        """Notificação JSON-RPC: não gera resposta (evita deadlock na leitura)."""
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        proc.stdin.flush()

    print("=== CLIENT TEST — protocolo MCP via subprocess ===")
    init = rpc("initialize", {"protocolVersion": "2024-11-05",
                              "capabilities": {},
                              "clientInfo": {"name": "test", "version": "1.0"}})
    print("initialize →", init["result"]["serverInfo"])
    notify("notifications/initialized")
    tools = rpc("tools/list")["result"]["tools"]
    print(f"tools/list → {len(tools)} tools: {[t['name'] for t in tools]}")

    print("\n-- tools/call get_account_info --")
    print(rpc("tools/call", {"name": "get_account_info",
                             "arguments": {}})["result"]["content"][0]["text"])

    print("\n-- tools/call calculate_fiborange_channel --")
    print(rpc("tools/call", {"name": "calculate_fiborange_channel",
                             "arguments": {"lookback": 20}})["result"]["content"][0]["text"])

    print("\n-- tools/call send_order (BUY 1 WIN) --")
    raw = rpc("tools/call", {"name": "send_order",
                             "arguments": {"side": "BUY", "volume": 1}})["result"]["content"][0]["text"]
    print(raw)
    ticket = json.loads(raw).get("ticket")

    print("\n-- tools/call get_positions --")
    print(rpc("tools/call", {"name": "get_positions",
                             "arguments": {}})["result"]["content"][0]["text"])

    if ticket is not None:
        print(f"\n-- tools/call close_position (ticket {ticket}) --")
        print(rpc("tools/call", {"name": "close_position",
                                 "arguments": {"ticket": ticket}})["result"]["content"][0]["text"])

    proc.stdin.close()
    proc.wait(timeout=10)
    print("\n[OK] Client test concluído — protocolo MCP funcionando.")
    return 0


def main() -> int:
    # Console Windows pode não ser UTF-8: força para evitar UnicodeEncodeError nos prints
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if "--selftest" in sys.argv:
        return _selftest()
    if "--client" in sys.argv:
        return _client_test()
    # Sem flags: roda como servidor MCP via stdio (para o Cline)
    run_server()
    return 0


if __name__ == "__main__":
    sys.exit(main())
