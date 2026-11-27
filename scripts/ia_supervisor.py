#!/usr/bin/env python3
"""
ia_supervisor.py — Camada de supervisionamento da IA (Cline) sobre o agente FIBORANGE.

Arquitetura "cérebro duplo":
  - AGENTE AUTÔNOMO (agent_fiborange.py): executa as regras mecânicas — canal,
    gatilho, score, gestão de posição, limites. Sem emoção, sem opinião.
  - IA SUPERVISORA (Cline): decide o MACRO — lê notícias, contexto de mercado,
    eventos e pode intervir no agente em tempo real escrevendo diretivas.

A IA fala com o agente através de UM arquivo JSON (config/ia_supervisor.json):

  {
    "modo": "ativo",              # "ativo" | "pausado" | "conservador"
    "vetar_direcao": ["SELL"],    # direções proibidas (ex.: notícia ruim)
    "max_trades_dia": 2,          # limita nº de operações por dia
    "fator_volume": 0.5,          # multiplica o volume (0.5 = metade)
    "observacoes": "Payroll forte as 09:30 — aguardar estabilizar."
  }

O agente devolve um MEMO (logs/memos_ia.json) com cada decisão e o porquê,
para a IA revisar, auditar e ajustar as diretivas.

Uso:
  python ia_supervisor.py --demo      # mostra como a IA interviria
  python ia_supervisor.py --memo      # mostra o memo do último backtest
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DIRETIVAS_JSON = BASE_DIR / "config" / "ia_supervisor.json"
MEMO_JSON = BASE_DIR / "logs" / "memos_ia.json"

DIRETIVAS_PADRAO = {
    "modo": "ativo",
    "vetar_direcao": [],
    "max_trades_dia": 99,
    "fator_volume": 1.0,
    "observacoes": "",
}


def carregar_diretivas() -> dict:
    """Lê config/ia_supervisor.json; se não existir, cria com o padrão."""
    if DIRETIVAS_JSON.exists():
        try:
            sup = json.loads(DIRETIVAS_JSON.read_text(encoding="utf-8"))
            # garante todas as chaves (mesmo se a IA escrever parcial)
            return {**DIRETIVAS_PADRAO, **sup}
        except Exception:
            pass
    return dict(DIRETIVAS_PADRAO)


def autoriza(sup: dict, side: str, dia: str, n_trades_dia: int) -> tuple[bool, str]:
    """IA decide se autoriza a entrada. Retorna (ok, motivo)."""
    if sup.get("modo") == "pausado":
        return False, "ia_pausado"
    if side in sup.get("vetar_direcao", []):
        return False, "ia_veto_direcao"
    if n_trades_dia >= int(sup.get("max_trades_dia", 99)):
        return False, "ia_max_trades"
    return True, "ia_ok"


def memo(acao: str, detalhe: dict, sup: dict) -> None:
    """Registra a decisão no memo para a IA revisar (JSON Lines)."""
    MEMO_JSON.parent.mkdir(parents=True, exist_ok=True)
    linha = {
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "acao": acao,
        "ia_observacoes": sup.get("observacoes", ""),
        "detalhe": detalhe,
    }
    with open(MEMO_JSON, "a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def limpar_memo() -> None:
    if MEMO_JSON.exists():
        MEMO_JSON.unlink()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if "--demo" in sys.argv:
        print("=== DEMO — como a IA (Cline) interviria no agente ===\n")
        cenarios = [
            ("Normal", {"modo": "ativo", "vetar_direcao": [], "max_trades_dia": 99,
                        "fator_volume": 1.0, "observacoes": "Contexto neutro"}),
            ("Pausado (antes do Copom)", {"modo": "pausado", "vetar_direcao": [],
                                          "max_trades_dia": 99, "fator_volume": 1.0,
                                          "observacoes": "Copom as 15:00 — sem entradas"}),
            ("Veto SELL (notícia tarifas)", {"modo": "ativo", "vetar_direcao": ["SELL"],
                                             "max_trades_dia": 99, "fator_volume": 1.0,
                                             "observacoes": "Tarifa nova nos EUA — evitar vendas"}),
            ("Conservador (volatilidade alta)", {"modo": "conservador", "vetar_direcao": [],
                                                 "max_trades_dia": 1, "fator_volume": 0.5,
                                                 "observacoes": "VIX subindo — risco reduzido"}),
        ]
        for nome, sup in cenarios:
            print(f"[{nome}]")
            for acao, sup_x, side, n in [("entrada", sup, "BUY", 0), ("entrada", sup, "SELL", 0),
                                         ("entrada", sup, "BUY", 2)]:
                ok, motivo = autoriza(sup_x, side, "2026-11-26", n)
                print(f"   {side} (trade #{n + 1}): {'AUTORIZA' if ok else 'BLOQUEIA'} ({motivo})")
            print()
        return 0
    if "--memo" in sys.argv:
        if not MEMO_JSON.exists():
            print("Memo vazio — rode o backtest do agente primeiro.")
            return 0
        print(f"=== MEMO DA IA ({MEMO_JSON.name}) ===\n")
        for ln in MEMO_JSON.read_text(encoding="utf-8").splitlines():
            m = json.loads(ln)
            d = m["detalhe"]
            print(f"[{m['ts']}] {m['acao']}: {d.get('gatilho', '?')} {d.get('lado', '?')} "
                  f"-> {d.get('resultado', d.get('motivo', '?'))} "
                  f"({d.get('pontos', '?')} pts)")
        return 0
    print("Uso: python ia_supervisor.py --demo | --memo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
