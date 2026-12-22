#!/usr/bin/env python3
"""Testes unitários do MCP-FIBORANGE (100% stdlib / unittest)."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import agent_fiborange as ag  # noqa: E402
import atualizar_eventos as ae  # noqa: E402
import auto_trader  # noqa: E402
import contracts  # noqa: E402
import ia_supervisor  # noqa: E402
import mock_fiborange_mcp as mock  # noqa: E402
import relatorio_janela  # noqa: E402
import relatorio_trades  # noqa: E402
import validar_csv  # noqa: E402


def _escrever_csv(path: Path, dia: str = "2026-12-01", base: float = 100000.0,
                  low_entry_candle: float | None = None) -> None:
    """CSV sintético com um rompimento comprável às 10:45 e alvo às 11:00."""
    linhas = []
    # 3 candles laterais (canal 300 pts: 99900..100200)
    for hhmm in ("10:00", "10:15", "10:30"):
        linhas.append([f"{dia} {hhmm}", base, base + 200, base - 100, base + 50, 1000])
    # candle de rompimento: close 100500 > high do canal
    linhas.append([f"{dia} 10:45", base + 50, base + 550, base + 50, base + 500, 2000])
    # candle de entrada (open) e que toca o alvo1 (R=150 -> alvo=100600 com fib_alvo=1)
    low_entry = base + 400 if low_entry_candle is None else low_entry_candle
    linhas.append([f"{dia} 11:00", base + 450, base + 750, low_entry, base + 600, 1500])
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


class TestContratos(unittest.TestCase):
    def test_tick_value_por_simbolo(self) -> None:
        self.assertEqual(contracts.spec("WIN$N")["tick_value"], 0.20)
        self.assertEqual(contracts.spec("BRL=X")["tick_value"], 0.10)
        self.assertEqual(contracts.spec("desconhecido")["tick_value"], 0.20)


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
        self.assertIsNotNone(ag.em_blackout(datetime(2026, 12, 1, 8, 45), eventos, 1.0, pre_horas=0.5))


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

    def test_intrabar_conservador_vs_otimista(self) -> None:
        csv_path = self.dir / "stop_antes_be.csv"
        # candle de entrada toca low abaixo do stop E high acima do partial_at
        _escrever_csv(csv_path, low_entry_candle=100250.0)
        os.environ["MOCK_DATA_CSV"] = str(csv_path)
        cfg = self._cfg()
        cfg.partial_at = 0.382
        cfg.intrabar_conservador = True
        tr_c, _ = ag.run_agent_backtest(cfg, 0, 24, eventos=[])
        cfg.intrabar_conservador = False
        tr_o, _ = ag.run_agent_backtest(cfg, 0, 24, eventos=[])
        self.assertEqual(tr_c[0]["resultado"], "LOSS")
        self.assertEqual(tr_o[0]["resultado"], "WIN")
        self.assertEqual(tr_c[0]["motivo"], "stop")

    def test_parcial_com_volume_2(self) -> None:
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        cfg = self._cfg()
        cfg.volume = 2
        cfg.partial_at = 0.382
        trades, _ = ag.run_agent_backtest(cfg, 0, 24, eventos=[])
        self.assertEqual(trades[0]["volume"], 2)
        self.assertTrue(trades[0]["parcial"])

    def test_tick_value_aplicado_no_brl(self) -> None:
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        cfg = self._cfg()
        cfg.tick_value = 0.10
        trades, stats = ag.run_agent_backtest(cfg, 0, 24, eventos=[])
        self.assertAlmostEqual(trades[0]["brl"], round(trades[0]["pontos"] * 0.10, 2))
        self.assertAlmostEqual(stats["brl_liquido"], round(trades[0]["pontos"] * 0.10, 2))

    def test_backtest_gera_trade(self) -> None:
        os.environ["MOCK_DATA_CSV"] = str(self.csv_a)
        trades, stats = ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["lado"], "BUY")
        self.assertEqual(stats["entradas"], 1)
        self.assertGreater(trades[0]["pontos"], 0)

    def test_backtest_ignora_fim_de_semana(self) -> None:
        csv_sabado = self.dir / "sabado.csv"
        _escrever_csv(csv_sabado, dia="2026-12-05")  # sábado
        os.environ["MOCK_DATA_CSV"] = str(csv_sabado)
        trades, stats = ag.run_agent_backtest(self._cfg(), 0, 24, eventos=[])
        self.assertEqual(trades, [])
        self.assertGreater(stats["skips"]["fim_semana"], 0)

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


class TestCalendario(unittest.TestCase):
    def test_regras_aproximadas_por_intervalo(self) -> None:
        ev = ae.buscar_regras(date(2027, 1, 1), date(2027, 1, 31))
        labels = [e["label"] for e in ev]
        self.assertTrue(any("Payroll" in x for x in labels))
        self.assertTrue(any("CPI" in x for x in labels))
        self.assertTrue(any("IPCA" in x for x in labels))
        self.assertTrue(all(e.get("aprox") for e in ev))
        datas = [(e["data"], e["inicio"], e["label"]) for e in ev]
        self.assertEqual(datas, sorted(datas))

    def test_tradingeconomics_normaliza_fuso_e_filtra(self) -> None:
        payload = [
            {"Country": "United States", "Importance": 3, "Event": "CPI",
             "Date": "2026-12-04T08:30:00-05:00"},
            {"Country": "United States", "Importance": 1, "Event": "Low",
             "Date": "2026-12-04T09:00:00-05:00"},
            {"Country": "Germany", "Importance": 3, "Event": "Outro",
             "Date": "2026-12-04T08:30:00-05:00"},
        ]
        orig = ae._get_json
        ae._get_json = lambda *a, **k: payload
        os.environ["TRADING_ECONOMICS_KEY"] = "x"
        try:
            ev = ae.buscar_tradingeconomics(date(2026, 12, 1), date(2026, 12, 31))
        finally:
            ae._get_json = orig
            os.environ.pop("TRADING_ECONOMICS_KEY", None)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["data"], "2026-12-04")
        self.assertEqual(ev[0]["inicio"], "10:30")
        self.assertIn("CPI", ev[0]["label"])

    def test_feriados_b3_2026(self) -> None:
        fer = {r["data"] for r in ae.feriados_b3([2026])}
        self.assertIn("2026-02-16", fer)  # Carnaval
        self.assertIn("2026-02-17", fer)
        self.assertIn("2026-04-03", fer)  # Paixão
        self.assertIn("2026-12-25", fer)
        self.assertIn("2026-12-31", fer)

    def test_backtest_ignora_feriado(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            csv_h = Path(td) / "natal.csv"
            _escrever_csv(csv_h, dia="2026-12-25")  # feriado B3
            os.environ["MOCK_DATA_CSV"] = str(csv_h)
            try:
                cfg = ag.AgentConfig()
                cfg.lookback = 1
                trades, stats = ag.run_agent_backtest(cfg, 0, 24, eventos=[])
            finally:
                os.environ.pop("MOCK_DATA_CSV", None)
            self.assertEqual(trades, [])
            self.assertGreater(stats["skips"]["feriado"], 0)


class TestDadosEAutoTrader(unittest.TestCase):
    def test_loader_deduplica_ordena_e_ignora_invalidos(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sujo.csv"
            p.write_text(
                "time,open,high,low,close,volume\n"
                "2026-12-01 10:15,100,110,90,105,1\n"
                "2026-12-01 10:00,100,110,90,105,1\n"
                "2026-12-01 10:15,100,120,90,115,2\n"
                "2026-12-01 10:30,abc,def,ghi,jkl,1\n"
                "2026-12-01 10:45,100,90,95,100,1\n",
                encoding="utf-8",
            )
            os.environ["MOCK_DATA_CSV"] = str(p)
            try:
                candles = mock._load_or_generate()
            finally:
                os.environ.pop("MOCK_DATA_CSV", None)
            self.assertEqual([c.time for c in candles],
                             ["2026-12-01 10:00", "2026-12-01 10:15"])
            self.assertEqual(candles[1].close, 115.0)

    def test_validar_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "v.csv"
            p.write_text(
                "time,open,high,low,close,volume\n"
                "2026-12-01 10:00,100,110,90,105,1\n"
                "2026-12-01 10:00,100,110,90,105,1\n"
                "2026-12-01 10:20,100,110,90,105,1\n"
                "2026-12-05 10:00,100,110,90,105,1\n"
                "2026-12-01 10:15,100,90,95,100,1\n",
                encoding="utf-8",
            )
            rel, limpos = validar_csv.validar(p)
            self.assertEqual(rel["validos"], 1)
            self.assertIn("duplicata", rel["problemas"])
            self.assertIn("fora_grid_m15", rel["problemas"])
            self.assertIn("fim_de_semana", rel["problemas"])
            self.assertIn("ohlc_invalido", rel["problemas"])
            self.assertEqual(len(limpos), 1)

    def test_api_key_env_fallback(self) -> None:
        os.environ["OPENROUTER_API_KEY"] = "test-key"
        try:
            self.assertEqual(auto_trader._api_key({"provedor": "openrouter", "api_key": ""}),
                             "test-key")
        finally:
            os.environ.pop("OPENROUTER_API_KEY", None)

    def test_frescor_bloqueia_stale_e_aceita_sintetico(self) -> None:
        from datetime import timedelta
        old = mock.Candle("2020-01-01 10:00", 1, 2, 0.5, 1.5, 1)
        cfg_live = {"fonte_dados": "yahoo", "seguranca": {"exigir_dados_frescos": True,
                                                         "max_idade_minutos": 60}}
        ok, _ = auto_trader.validar_frescor(cfg_live, [old])
        self.assertFalse(ok)
        recent = mock.Candle((datetime.now() - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M"),
                             1, 2, 0.5, 1.5, 1)
        ok, _ = auto_trader.validar_frescor(cfg_live, [recent])
        self.assertTrue(ok)
        ok, _ = auto_trader.validar_frescor(
            {"fonte_dados": "sintetico", "seguranca": {}}, [old])
        self.assertTrue(ok)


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
            self.assertIn("Profit factor", rel)


if __name__ == "__main__":
    unittest.main()
