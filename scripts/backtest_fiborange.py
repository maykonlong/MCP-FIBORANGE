#!/usr/bin/env python3
"""
backtest_fiborange.py — Backtest da estratégia FIBORANGE sobre os candles do mock.

Regras reproduzidas (mesmas do mock_fiborange_mcp):
  - Canal de Referência (CR): maior high / menor low dos últimos `lookback` candles.
  - Gatilho: candle que FECHA fora do CR (acima do topo → BUY; abaixo da base → SELL),
    apenas quando o horário do candle-gatilho estiver na janela de entrada (10h00–12h00).
  - Entrada: abertura do candle seguinte.
  - Stop técnico: extremidade oposta do CR (base p/ compra, topo p/ venda).
  - Alvo: 1 canal (100% da extensão do CR).
  - Break Even: quando o preço percorre 50% do canal a favor, stop move para a entrada.
  - Uma posição por vez (sem sobreposição).

Saída: quantidade de entradas, trades vencedores/perdedores/zero a zero (BE),
pontos ganhos, pontos perdidos e resultado líquido (pontos e R$).

Uso:
  python backtest_fiborange.py            # janela padrão 10h–12h, lookback 20
  python backtest_fiborange.py --inicio 9 --fim 12 --lookback 20
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mock_fiborange_mcp import TICK_VALUE, _load_or_generate  # noqa: E402

TIME_FMT = "%Y-%m-%d %H:%M"


def run_backtest(lookback: int, hour_start: int, hour_end: int) -> tuple[list[dict], dict]:
    candles = _load_or_generate()
    n = len(candles)
    trades: list[dict] = []

    i = lookback
    while i < n - 1:
        c = candles[i]
        t = datetime.strptime(c.time, TIME_FMT)
        if not (hour_start <= t.hour < hour_end):
            i += 1
            continue

        window = candles[i - lookback:i]
        high = max(x.high for x in window)
        low = min(x.low for x in window)
        size = high - low
        if size <= 0:
            i += 1
            continue

        side = None
        if c.close > high:
            side = "BUY"
        elif c.close < low:
            side = "SELL"
        if side is None:
            i += 1
            continue

        entry_candle = candles[i + 1]
        entry = entry_candle.open
        if side == "BUY":
            stop = low
            target = entry + size
            be_trigger = entry + size * 0.5
        else:
            stop = high
            target = entry - size
            be_trigger = entry - size * 0.5

        be_moved = False
        exit_price = None
        exit_j = i + 1
        j = i + 1
        while j < n:
            k = candles[j]
            if side == "BUY":
                if k.low <= stop:          # stop primeiro (conservador)
                    exit_price = stop
                    break
                if not be_moved and k.high >= be_trigger:
                    stop = entry           # Break Even aos 50%
                    be_moved = True
                if k.high >= target:
                    exit_price = target
                    break
            else:
                if k.high >= stop:
                    exit_price = stop
                    break
                if not be_moved and k.low <= be_trigger:
                    stop = entry
                    be_moved = True
                if k.low <= target:
                    exit_price = target
                    break
            j += 1

        if exit_price is None:             # posição aberta até o fim dos dados
            exit_price = candles[-1].close
            exit_j = n - 1
        else:
            exit_j = j

        pts = (exit_price - entry) if side == "BUY" else (entry - exit_price)
        trades.append({
            "gatilho": c.time,
            "entrada": entry_candle.time,
            "saida": candles[exit_j].time,
            "lado": side,
            "preco_entrada": round(entry, 1),
            "preco_saida": round(exit_price, 1),
            "pontos": round(pts, 1),
            "brl": round(pts * TICK_VALUE, 2),
            "be": be_moved,
            "resultado": "WIN" if pts > 0.01 else "LOSS" if pts < -0.01 else "BE",
        })
        i = exit_j + 1                     # uma posição por vez

    wins = [t for t in trades if t["resultado"] == "WIN"]
    losses = [t for t in trades if t["resultado"] == "LOSS"]
    bes = [t for t in trades if t["resultado"] == "BE"]
    stats = {
        "candles": n,
        "periodo": f"{candles[0].time} -> {candles[-1].time}",
        "janela": f"{hour_start:02d}:00-{hour_end:02d}:00",
        "lookback": lookback,
        "entradas": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "be": len(bes),
        "pontos_ganhos": round(sum(t["pontos"] for t in wins), 1),
        "pontos_perdidos": round(sum(t["pontos"] for t in losses), 1),
        "pontos_liquido": round(sum(t["pontos"] for t in trades), 1),
        "brl_liquido": round(sum(t["brl"] for t in trades), 2),
    }
    return trades, stats


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    ap = argparse.ArgumentParser(description="Backtest FIBORANGE (janela 10h-12h)")
    ap.add_argument("--inicio", type=int, default=10)
    ap.add_argument("--fim", type=int, default=12)
    ap.add_argument("--lookback", type=int, default=20)
    args = ap.parse_args()

    trades, stats = run_backtest(args.lookback, args.inicio, args.fim)

    print("=== BACKTEST FIBORANGE (mock WIN$N, M15) ===")
    print(f"Dados:        {stats['periodo']} ({stats['candles']} candles)")
    print(f"Janela entr.: {stats['janela']} | lookback: {stats['lookback']} candles\n")
    print(f"Entradas:     {stats['entradas']}")
    print(f"Ganhos (WIN): {stats['wins']}")
    print(f"Perdas (LOSS): {stats['losses']}")
    print(f"Zero a zero (BE): {stats['be']}")
    print(f"Pontos ganhos:  {stats['pontos_ganhos']}")
    print(f"Pontos perdidos: {stats['pontos_perdidos']}")
    print(f"Resultado liquido: {stats['pontos_liquido']} pts "
          f"(R$ {stats['brl_liquido']})\n")

    if trades:
        print(f"{'Gatilho':<18}{'Entrada':<18}{'Saida':<18}{'Lado':<6}"
              f"{'Entr.':>9}{'Saida':>10}{'Pts':>9}{'R$':>9}{'BE':>4}{'Res':>6}")
        for t in trades:
            print(f"{t['gatilho']:<18}{t['entrada']:<18}{t['saida']:<18}{t['lado']:<6}"
                  f"{t['preco_entrada']:>9.1f}{t['preco_saida']:>10.1f}"
                  f"{t['pontos']:>9.1f}{t['brl']:>9.2f}"
                  f"{'sim' if t['be'] else '-':>4}{t['resultado']:>6}")
    else:
        print("Nenhum gatilho FIBORANGE ocorreu na janela especificada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
