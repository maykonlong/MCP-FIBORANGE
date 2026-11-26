#!/usr/bin/env python3
"""Probe: quais símbolos reais do WIN/IBOV estão disponíveis via yfinance?"""
import sys

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

import yfinance as yf

CANDIDATOS = ["WIN=F", "IBOV=F", "^BVSP", "B3SA3.SA", "WINQ25.CME", "WDO=F"]

for sym in CANDIDATOS:
    try:
        t = yf.Ticker(sym)
        df = t.history(period="60d", interval="15m")
        if df.empty:
            df = t.history(period="30d", interval="1d")
        if df.empty:
            print(f"{sym:<12} SEM DADOS")
        else:
            print(f"{sym:<12} OK  {len(df)} barras  "
                  f"{df.index[0]} -> {df.index[-1]}  "
                  f"fechamento: {df['Close'].iloc[-1]:.2f}")
    except Exception as e:
        print(f"{sym:<12} ERRO: {type(e).__name__}: {e}")
