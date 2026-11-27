#!/usr/bin/env python3
"""
validate_mt5_mcp.py — Valida a conexão com o servidor MCP nativo do MetaTrader 5.

Implementa o protocolo MCP Streamable HTTP com a biblioteca padrão do Python
(sem dependências externas):

  1. POST initialize  → obtém a session id (header mcp-session-id)
  2. POST notifications/initialized
  3. POST tools/list  → lista as tools expostas pelo MT5

Uso:
  python validate_mt5_mcp.py
  python validate_mt5_mcp.py --token SEU_TOKEN
  python validate_mt5_mcp.py --url http://127.0.0.1:22346/mcp --token SEU_TOKEN

O token Bearer é obtido em: MT5 → Ferramentas → Opções → aba MCP → Copiar.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

DEFAULT_URL = "http://127.0.0.1:22346/mcp"
PROTOCOL_VERSION = "2025-03-26"
CLIENT_INFO = {"name": "mcp-fiborange-validator", "version": "1.0.0"}

# Accept exigido pelo spec MCP Streamable HTTP: o servidor pode responder
# com application/json ou text/event-stream.
HEADERS_BASE = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}


def parse_response_body(raw: bytes) -> dict[str, Any] | None:
    """Aceita tanto JSON puro quanto resposta SSE (linhas 'data: {...}')."""
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return None
    if text.startswith("{"):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    # Formato SSE: extrair o último evento 'data:' que contenha JSON-RPC
    payload: dict[str, Any] | None = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            chunk = line[5:].strip()
            try:
                obj = json.loads(chunk)
                if "result" in obj or "error" in obj:
                    payload = obj
            except json.JSONDecodeError:
                continue
    return payload


def post(
    url: str,
    body: dict[str, Any],
    token: str,
    session_id: str | None = None,
    timeout: float = 10.0,
) -> tuple[int, dict[str, Any] | None, str | None]:
    """Faz um POST JSON-RPC e retorna (status, corpo, session_id)."""
    data = json.dumps(body).encode("utf-8")
    headers = dict(HEADERS_BASE)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if session_id:
        headers["mcp-session-id"] = session_id
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get("mcp-session-id")
            raw = resp.read()
            return resp.status, parse_response_body(raw), sid
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        print(f"[ERRO] HTTP {e.code} — {detail}", file=sys.stderr)
        return e.code, None, None
    except urllib.error.URLError as e:
        print(f"[ERRO] Falha de conexão: {e.reason}", file=sys.stderr)
        print(
            "\nVerifique:\n"
            "  - O MetaTrader 5 está aberto e logado?\n"
            "  - O servidor MCP está habilitado em Ferramentas → Opções → aba MCP?\n"
            "  - A URL/porta estão corretas (padrão http://127.0.0.1:22346/mcp)?",
            file=sys.stderr,
        )
        return 0, None, None

def next_id(state: dict[str, int]) -> int:
    state["id"] += 1
    return state["id"]


def main() -> int:
    ap = argparse.ArgumentParser(description="Valida o MCP nativo do MT5")
    ap.add_argument("--url", default=DEFAULT_URL, help=f"Endpoint MCP (padrão: {DEFAULT_URL})")
    ap.add_argument("--token", default=None, help="Bearer token (ou use MT5_MCP_TOKEN / prompt)")
    ap.add_argument("--timeout", type=float, default=10.0)
    args = ap.parse_args()

    token = args.token or os.environ.get("MT5_MCP_TOKEN") or getpass.getpass(
        "Bearer token do MT5 (aba MCP → Copiar): "
    )

    ids = {"id": 0}
    print(f"→ Testando {args.url}")

    # 1) initialize
    init_body = {
        "jsonrpc": "2.0",
        "id": next_id(ids),
        "method": "initialize",
        "params": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": CLIENT_INFO,
        },
    }
    status, resp, session_id = post(args.url, init_body, token, timeout=args.timeout)
    if status == 401:
        print("[ERRO] 401 Unauthorized — token Bearer inválido ou expirado.", file=sys.stderr)
        print("Recopie o token no MT5: Ferramentas → Opções → aba MCP → Copiar.", file=sys.stderr)
        return 2
    if status != 200 or resp is None or "result" not in resp:
        print("[ERRO] O servidor não respondeu ao initialize corretamente.", file=sys.stderr)
        if resp:
            print(json.dumps(resp, ensure_ascii=False)[:500], file=sys.stderr)
        return 2

    info = resp["result"].get("serverInfo", {})
    print(f"[OK] initialize aceito — servidor: {info.get('name', '?')} {info.get('version', '')}")
    if session_id:
        print(f"[OK] session id: {session_id}")

    # 2) notifications/initialized
    note_body = {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
    post(args.url, note_body, token, session_id, timeout=args.timeout)
    print("[OK] sessão inicializada")

    # 3) tools/list
    tools_body = {"jsonrpc": "2.0", "id": next_id(ids), "method": "tools/list", "params": {}}
    status, resp, _ = post(args.url, tools_body, token, session_id, timeout=args.timeout)
    if status != 200 or resp is None or "result" not in resp:
        print("[ERRO] Falha ao listar tools.", file=sys.stderr)
        if resp:
            print(json.dumps(resp, ensure_ascii=False)[:500], file=sys.stderr)
        return 2

    tools = resp["result"].get("tools", [])
    print(f"\n[OK] {len(tools)} tools disponíveis no MT5:")
    for t in tools:
        name = t.get("name", "?")
        desc = (t.get("description") or "").strip().splitlines()[0][:90]
        print(f"  - {name}: {desc}")

    print("\n✅ Conexão MCP com o MT5 validada com sucesso.")
    print("Próximo passo: colar a config em cline_mcp_settings.json (ver docs/SETUP_MT5_MCP.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
