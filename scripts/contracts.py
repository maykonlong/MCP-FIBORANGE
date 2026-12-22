#!/usr/bin/env python3
"""contracts.py — Especificações de contrato por símbolo (stdlib).

Centraliza o valor em R$ por ponto, custo round-trip e fator de escala para
que o motor e os relatórios não usem o multiplicador do WIN em outros ativos.

Observação: para BRL=X (Mini Dólar / WDO) o CSV é escalado ×100.000; nessa
escala 1 "ponto" = 0,00001 BRL/USD. Em um minicontrato de US$ 10.000 isso
vale R$ 0,10 por ponto. Ajuste se você usar contrato cheio ou outro CSV.
"""
from __future__ import annotations

CONTRACTS: dict[str, dict[str, float]] = {
    "WIN$N": {"tick_value": 0.20, "custo_pts": 9.0, "scale": 1.0},
    "IBOV": {"tick_value": 0.20, "custo_pts": 9.0, "scale": 1.0},
    "^BVSP": {"tick_value": 0.20, "custo_pts": 9.0, "scale": 1.0},
    "BRL=X": {"tick_value": 0.10, "custo_pts": 9.0, "scale": 100_000.0},
    "WDO$N": {"tick_value": 0.10, "custo_pts": 9.0, "scale": 100_000.0},
}

PADRAO = CONTRACTS["WIN$N"]


def spec(symbol: str) -> dict[str, float]:
    """Retorna a especificação do símbolo (fallback: WIN$N)."""
    if not symbol:
        return dict(PADRAO)
    return dict(CONTRACTS.get(symbol.upper(), PADRAO))
