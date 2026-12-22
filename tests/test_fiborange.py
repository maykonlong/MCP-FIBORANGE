#!/usr/bin/env python3
"""Testes unitários do MCP-FIBORANGE (100% stdlib / unittest)."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import agent_fiborange as ag  # noqa: E402
import ia_supervisor  # noqa: E402
import relatorio_janela  # noqa: E402
import relatorio_trades  # noqa: E402


def _escrever_csv(path: Path, dia: str = "2026-12-01", base: float = 100000.0) -> None:
    """CSV sintético com um rompimento comprável às 10:45 e alvo às 11:00."""
    linhas = []
    # 3 candles laterais (canal 300 pts: 99900..100200)
    for hhmm in ("10:00", "10:15", "10:30"):
        linhas.append([f"{dia} {hhmm}", base, base + 200, base - 100, base + 50, 1000])
    # candle de rompimento: close 100500 > high do canal
    linhas.append([f"{dia} 10:45", base + 50, base + 550, base + 50, base + 500, 2000])
    # candle de entrada (open) e que toca o alvo1 (R=150 -> alvo=100600 com fib_alvo=1)
    linhas.append([f"{dia} 11:00", base + 450, base + 750, base + 400, base + 600, 1500])
    linhas.append([f"{dia} 11:15", base + 600, base + 650, base + 550, base + 620, 1000])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        w.writerows(linhas)


class TestPerfis(unittest.TestCase):
    def test_min_score_por_perfil(self) -> None:
        self.assertEqual(ag.perfil("conservador").min_score, 0.55)
        self.assertEqual(ag.perfil("conservador_55").min_score, 0.55)
        self.assertEqual(ag.perfil("equilibrado").min_score, 0.50)
        self.assertEqual(ag.perfil("equilibrado_50").min_score, 0.50)
        self.assertEqual(ag.perfil("moderado").min_score, 0.50)
        self.assertEqual(ag.perfil("assertivo").min_score, 0.45)
        self.assertEqual(ag.perfil("assertivo_45").min_score, 0.45)
        self.assertEqual(ag.perfil("agressivo").min_score, 0.45)

    def test_perfil_invalido(self) -> None:
        with self.assertRaises(ValueError):
            ag.perfil("nao_existe")

    def test_sessoes(self) -> None:
        self.assertTrue(ag.hora_ok("10:00")[0])
        self.assertFalse(ag.hora_ok("12:00")[0])
        self.assertTrue(ag.hora_ok("15:00")[0])
        self.assertFalse(ag.hora_ok("17:30")[0])


class TestRegras(unittest.TestCase):
    def test_score_gatilho_limites(self) -> None:
        c = ag.Candle if hasattr(ag, "Candle") else None
        from mock_fiborange_mcp import Candle

        cand = Candle("2026-12-01 10:00", 100.0, 100.0, 100.0, 150.0, 1)
        sc = ag.score_gatilho(cand, 300.0)
        self.assertGreaterEqual(sc, 0.0)
        self.assertLessEqual(sc, 1.0)
        self.assertAlmostEqual(ag.score_gatilho(cand, 0.0), 0.0)

    def test_blackout(self) -> None:
        eventos = [{"data": "2026-12-01", "inicio": "09:00", "fim": "10:00", "label": "Teste"}]
        self.assertIsNotNone(ag.em_blackout(datetime(2026, 12, 1, 9, 30), eventos, 1.0))
        self.assertIsNotNone(ag.em_blackout(datetime(2026, 12, 1, 10, 30), eventos, 1.0))
        self.assertIsNone(ag.em_blackout(datetime(2026, 12, 1, 14, 0), eventos, 1.0))
        self.assertIsNone(ag.em_blackout(datetime(2026, 12, 2, 9, 30), eventos, 1.0))


class TestBacktest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.csv_a = self.dir / "a.csv"
        self.csv_b = self.dir / "b.csv"
        _escrever_csv(self.csv_a, dia="2026-12-01")
        _escrever_csv(self.csv_b, dia="2026-12-02")
        self._memo_orig = ia_supervisor.MEMO_JSON
        ia_supervisor.MEMO_JSON = self.dir / "memos_ia.json"

    def tearDown(self) -> None:
        ia_supervisor.MEMO_JSON = self._memo_orig
        os.environ.pop("MOCK_DATA_CSV", None)
        self.tmp.cleanup()

    def _cfg(self) -> ag.AgentConfig:
        cfg = ag.AgentConfig()
        cfg.lookback = 3
        cfg.atr_min = 100.0
        cfg.atr_max = 10000.0
        cfg.min_score = 0.0
        cfg.fib_pullback = False
        cfg.confirmar_gatilho = False
        cfg.filtro_tendencia = True
        cfg.partial_at = 10.0
        cfg.trail_at = 10.0
        cfg.protetor_at = 10.0
        cfg.fib_alvo = 1.0
        cfg.fib_alvo2 = 2.0
        cfg.stop_pct = 0.5
        cfg.stop_diario = 250.0
        cfg.meta_diaria = 500.0
        cfg.volume = 1
        return cfg

    def test_mock_data_csv_respeita_env_em_runtime(self) -> None:
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        _, st_a = ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        os.environ["MOCK_DATA_CSV"] = str(self.csv_b)
        _, st_b = ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        self.assertTrue(st_a["periodo"].startswith("2026-12-01"))
        self.assertTrue(st_b["periodo"].startswith("2026-12-02"))
        self.assertNotEqual(st_a["periodo"], st_b["periodo"])

    def test_backtest_gera_trade(self) -> None:
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        trades, stats = ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["lado"], "BUY")
        self.assertEqual(stats["entradas"], 1)
        self.assertGreater(trades[0]["pontos"], 0)

    def test_backtest_nao_apaga_memo_por_padrao(self) -> None:
        ia_supervisor.MEMO_JSON.parent.mkdir(parents=True, exist_ok=True)
        ia_supervisor.MEMO_JSON.write_text('{"sentinel": true}\n', encoding="utf-8")
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        conteudo = ia_supervisor.MEMO_JSON.read_text(encoding="utf-8")
        self.assertIn('"sentinel": true', conteudo)

    def test_backtest_pode_limpar_memo_quando_solicitado(self) -> None:
        ia_supervisor.MEMO_JSON.parent.mkdir(parents=True, exist_ok=True)
        ia_supervisor.MEMO_JSON.write_text('{"sentinel": true}\n', encoding="utf-8")
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[], limpar_memo_inicio=True)
        conteudo = ia_supervisor.MEMO_JSON.read_text(encoding="utf-8")
        self.assertNotIn('"sentinel": true', conteudo)


class TestCLIs(unittest.TestCase):
    def test_dolar_help_nao_quebra(self) -> None:
        p = subprocess.run(
            [sys.executable, str(SCRIPTS / "agent_fiborange_dolar.py"), "--help"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("--perfil", p.stdout)

    def test_relatorio_trades_ponto_real_configuravel(self) -> None:
        trades = [
            {"data": "2026-12-01", "ativo": "Dólar", "min_score": 0.5,
             "pontos": 100.0, "resultado": "WIN"},
        ]
        rel = relatorio_trades.gerar_relatorio(trades, "Dólar", 0.5, ponto_real=10.0)
        self.assertIn("+1,000.00", rel)

    def test_relatorio_janela_dias_sem_trade(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "d.csv"
            _escrever_csv(csv_path, dia="2026-12-01")
            datas = ["2026-12-01", "2026-12-02"]
            trades = [{"gatilho": "2026-12-01 10:45", "lado": "BUY",
                       "preco_entrada": 100050.0, "preco_saida": 100600.0,
                       "pontos": 145.0, "motivo": "alvo1", "resultado": "WIN"}]
            rel = relatorio_janela.gerar_relatorio(
                trades, {"periodo": "2026-12-01 10:00 -> 2026-12-01 11:15"},
                datas, "equilibrado_50", 2,
            )
            self.assertIn("SEM TRADE", rel)
            self.assertIn("TOTAL", rel)
            self.assertIn("+29.00", rel)


if __name__ == "__main__":
    unittest.main()
