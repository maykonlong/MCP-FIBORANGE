# agent_fiborange_dolar.py
# Módulo especializado para backtest FIBORANGE com o par DÓLAR (BRL=X).
#
# Diferenças em relação ao agente geral (agent_fiborange.py):
# - Os valores do CSV já vêm escalados ×100.000 (ex.: cotação 5,4325 BRL/USD
#   vira 543.250 "pontos" na estratégia).
# - O band ATR [250, 3000] pts corresponde a movimentos originais de
#   0,0025 a 0,030 BRL em candles de 15 minutos — faixa saudável para
#   rompimentos de canal na estratégia assertiva.
# - Se o CSV tiver candles degenerados (open=high=low=close), o engine
#   considera size=0 e rejeita como volatilidade, gerando 0 trades.
#   Nesse caso, recomenda-se usar dados reais do Yahoo (baixar_dolar_yahoo.py)
#   ou ajustar o gerador synthetic para garantir high-low ≥ 30 pts (original)
#   antes do escala.
#
# Autoři: Maykon Silva (MCP-FIBORANGE)
# Versão: 1.0 — 2026-11-XX

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# ── Configuração do agente (cópia leve do agent_fiborange.py) ───────────────
from agent_fiborange import (
    AgentConfig,
    TIME_FMT,
    hora_ok,
    load_eventos,
    em_blackout,
    score_gatilho,
    run_agent_backtest,
    perfil,
)

# ── Caminhos padrões ────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
def carregar_csv_dolar(caminho_csv: str, scale: float = 100_000) -> list[dict]:
    """Carrega CSV de dólar já escalado ou não.

    Se *scale* for informado (padrão 100_000), multiplica open/high/low/close
    por esse fator para converter de BRL para "pontos" da estratégia.
    """
    with open(caminho_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    if scale is not None and scale != 1.0:
        for c in rows:
            for key in ("open", "high", "low", "close"):
                c[key] = float(c[key]) * scale
            c["volume"] = int(c.get("volume") or 0)
    else:
        for c in rows:
            for key in ("open", "high", "low", "close"):
                c[key] = float(c[key])
            c["volume"] = int(c.get("volume") or 0)
    return rows


def run_dolar_backtest(
    csv_path: str,
    perfil_nome: str = "dolar_assertivo",
    scale: float = 100_000,
    hour_start: int = 0,
    hour_end: int = 24,
) -> tuple[list[dict], dict]:
    """Executa backtest de 15m do dólar com o perfil escolhido.

    Se *scale* != 1, gera um CSV temporário já escalado (×scale) e aponta o
    engine para ele. Assim o usuário pode passar um CSV cru (BRL) ou já
    escalado (com --scale 1).
    """
    if perfil_nome.startswith("dolar_"):
        cfg = perfil_dolar(perfil_nome)
    else:
        cfg = perfil(perfil_nome)
    path = csv_path
    tmp_path = None

    if scale is not None and scale != 1.0:
        rows = carregar_csv_dolar(csv_path, scale=scale)
        tmp_path = str(Path(csv_path).with_suffix("")) + "_scaled_tmp.csv"
        with open(tmp_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
            w.writeheader()
            for r in rows:
                w.writerow({
                    "time": r["time"],
                    "open": round(r["open"], 1),
                    "high": round(r["high"], 1),
                    "low": round(r["low"], 1),
                    "close": round(r["close"], 1),
                    "volume": r["volume"],
                })
        path = tmp_path

    os.environ["MOCK_DATA_CSV"] = path
    try:
        trades, stats = run_agent_backtest(cfg, hour_start, hour_end)
    finally:
        os.environ.pop("MOCK_DATA_CSV", None)
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return trades, stats


def baixar_dolar_yahoo(intervalo: str = "15m", periodo: str = "1mo") -> str:
    """Baixa dados do Yahoo Finance para BRL=X e salva CSV em data/.

    Retorna o caminho do arquivo CSV gerado.
    """
    from baixar_dados_yahoo import baixar
    from pathlib import Path

    base = Path(__file__).resolve().parent.parent
    csv_path = base / "data" / "_dl_dolar_yahoo.csv"
    candles = baixar("BRL=X", intervalo, periodo)

    # Converte para CSV simples (time,open,high,low,close,volume)
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["time", "open", "high", "low", "close", "volume"])
        w.writeheader()
        for c in candles:
            w.writerow({
                "time": c["time"],
                "open": c["open"],
                "high": c["high"],
                "low": c["low"],
                "close": c["close"],
                "volume": int(c.get("volume") or 0),
            })
    return str(csv_path)
# ── Perfis específicos para DÓLAR (BRL=X escalado ×100.000) ──────────────────
def perfil_dolar_assertivo() -> AgentConfig:
    """
    Assertivo para dólar (BRL=X ×100.000):
    - Lookback mais curto (12 candles = 3h): dólar reage mais rápido
    - ATR [200, 4000] pts: ruído menor e spikes maiores permitidos
    - Score 0.40: mais entradas, menos filtro
    - Alvo 161.8%R (não 261.8%): dólar tende a reverter mais rápido
    - Trailing mais agressivo (inicia 0.5R, dist 0.5R)
    - Stop diário R$ 100 (500 pts), meta R$ 200 (1000 pts)
    """
    cfg = AgentConfig()
    # Volatilidade
    cfg.lookback = 12
    cfg.atr_min = 200.0
    cfg.atr_max = 4000.0
    cfg.min_score = 0.40
    # Gestão — deixar correr mas proteger
    cfg.partial_at = 0.382
    cfg.be_buffer = 0.236
    cfg.trail_at = 0.5
    cfg.trail_dist = 0.5
    cfg.fib_alvo = 1.618
    cfg.fib_alvo2 = 2.618
    cfg.protetor_at = 0.5
    cfg.protetor_saida = 0.15
    # Risco — limites reais de R$
    cfg.stop_diario = 500.0   # R$ 100/dia (500 pts × R$ 0.20)
    cfg.meta_diaria = 1000.0  # R$ 200/dia
    cfg.stop_semanal = 1000.0 # R$ 200/semana
    return cfg


def perfil_dolar_conservador() -> AgentConfig:
    """Conservador para dólar: sai cedo, garante lucro pequeno."""
    cfg = AgentConfig()
    cfg.lookback = 15
    cfg.atr_min = 250.0
    cfg.atr_max = 3000.0
    cfg.min_score = 0.45
    cfg.partial_at = 0.618
    cfg.be_buffer = 0.382
    cfg.trail_at = 0.8
    cfg.trail_dist = 0.382
    cfg.fib_alvo = 1.618
    cfg.fib_alvo2 = 2.0
    cfg.protetor_at = 0.3
    cfg.protetor_saida = 0.1
    cfg.stop_diario = 250.0   # R$ 50
    cfg.meta_diaria = 500.0   # R$ 100
    return cfg


def perfil_dolar_equilibrado() -> AgentConfig:
    """Equilibrado para dólar."""
    cfg = AgentConfig()
    cfg.lookback = 15
    cfg.atr_min = 200.0
    cfg.atr_max = 3500.0
    cfg.min_score = 0.42
    cfg.partial_at = 0.5
    cfg.be_buffer = 0.236
    cfg.trail_at = 0.618
    cfg.trail_dist = 0.5
    cfg.fib_alvo = 2.0
    cfg.fib_alvo2 = 3.0
    cfg.protetor_at = 0.5
    cfg.protetor_saida = 0.1
    cfg.stop_diario = 375.0   # R$ 75
    cfg.meta_diaria = 750.0   # R$ 150
    return cfg


PERFIS_DOLAR = {
    "dolar_conservador": perfil_dolar_conservador,
    "dolar_assertivo": perfil_dolar_assertivo,
    "dolar_equilibrado": perfil_dolar_equilibrado,
}


def perfil_dolar(nome: str) -> AgentConfig:
    """Retorna config de perfil específico para dólar."""
    fn = PERFIS_DOLAR.get((nome or "dolar_assertivo").lower())
    if fn is None:
        raise ValueError(f"Perfil dólar inválido: {nome}. Disponíveis: {list(PERFIS_DOLAR)}")
    return fn()


# ── Demo rápido ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Backtest Dólar FIBORANGE")
    ap.add_argument(
        "--csv", type=str, default=None, help="Caminho para CSV de dólar (escalado ou não)"
    )
    ap.add_argument(
        "--perfil",
        type=str,
        default="assertivo",
        choices=["conservador", "assertivo", "equilibrado"],
        help="Perfil de risco",
    )
    ap.add_argument(
        "--perfil",
        type=str,
        default="dolar_assertivo",
        choices=[
            "dolar_conservador",
            "dolar_assertivo",
            "dolar_equilibrado",
            "conservador",
            "assertivo",
            "equilibrado",
        ],
        help="Perfil de risco (dolar_*: para BRL=X / conservador/assertivo/equilibrado: agente geral)",
    )
    ap.add_argument(
        "--scale",
        type=float,
        default=100_000,
        help="Fator de escala do CSV (padrão 100_000). Use 1 se CSV já estiver em pts.",
    )
    ap.add_argument(
        "--dolar-yahoo", action="store_true", help="Baixar dados atuais do Yahoo (BRL=X)"
    )
    args = ap.parse_args()

    if args.dolar_yahoo:
        path = baixar_dolar_yahoo()
        print(f"CSV baixado: {path}")
        args.csv = path

    if not args.csv:
        print("É necessário informar --csv ou --dolar-yahoo")
        sys.exit(1)

    csv_escalado = str(
        Path(args.csv).resolve()
    )

    trades, stats = run_dolar_backtest(
        csv_escalado, perfil_nome=args.perfil, scale=args.scale
    )

    custo_trade = stats.get("custo_pts", 0)
    total_trades = len(trades)
    wins = sum(1 for t in trades if t.get("resultado") == "WIN")
    losses = sum(1 for t in trades if t.get("resultado") == "LOSS")
    be = total_trades - wins - losses
    pts_liquido = stats.get("pontos_liquido", 0)
    brl_liquido = pts_liquido * 0.20

    print(f"\n=== RELATÓRIO BACKTEST DÓLAR ===")
    print(f"Perfil: {args.perfil}  |  CSV: {args.csv}")
    if args.scale != 1:
        print(f"Fator de escala: {args.scale:,} (valores já em pts ×{args.scale/100_000:.0f}k)")
    print(f"Total de trades: {total_trades}  |  WIN: {wins}  |  LOSS: {losses}  |  BE: {be}")
    print(f"Pontos líquidos: {pts_liquido:+.1f}  |  R$ {brl_liquido:+.2f}")
    print(f"Skips: {stats.get('skips', {})}")
    if total_trades == 0:
        print(
            "\nNenhum trade gerado. Verifique se o CSV tem ranges de canal "
            "adequados (high-low ≥ 30 pts *antes* da escala de 100.000)."
        )
    ap.add_argument(
        "--perfil",
        type=str,
        default="dolar_assertivo",
        choices=[
            "dolar_conservador",
            "dolar_assertivo",
            "dolar_equilibrado",
            "conservador",
            "assertivo",
            "equilibrado",
        ],
        help="Perfil de risco (dolar_*: para BRL=X / conservador/assertivo/equilibrado: agente geral)",
    )

    return 0
    ap.add_argument(
        "--perfil",
        type=str,
        default="dolar_assertivo",
        choices=[
            "dolar_conservador",
            "dolar_assertivo",
            "dolar_equilibrado",
            "conservador",
            "assertivo",
            "equilibrado",
        ],
        help="Perfil de risco (dolar_*: para BRL=X / conservador/assertivo/equilibrado: agente geral)",
    )