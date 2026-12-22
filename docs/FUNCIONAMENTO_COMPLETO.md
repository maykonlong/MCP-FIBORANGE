# 📖 GUIA COMPLETO DE FUNCIONAMENTO (para qualquer IA entender em 5 minutos)

Este guia é auto-contido: explica **cada arquivo**, **cada parâmetro**, **cada comando** e **como os dados fluem** do download até o relatório final. Se você é uma IA recebendo este repositório, leia esta seção inteira — ela é o "manual de instruções" definitivo.

### 1. Visão geral em 30 segundos

```
Yahoo/MT5  →  CSV (data/*.csv)  →  agent_fiborange.py (motor)  →  backtest  →  logs/*.txt
                   ↑                                      ↑
                   │                                      │
            baixar_dados_yahoo.py                  perfis (conservador/assertivo/equilibrado)
                   │                                      │
                   └────────────── dados reais ───────────┘
```

- **Dados:** candles M15 (15 minutos) do Ibovespa (`^BVSP`) ou do WIN$N real.
- **Motor:** `agent_fiborange.py` contém a classe `AgentConfig` (parâmetros), as funções de decisão (`hora_ok`, `em_blackout`, `score_gatilho`), e a função principal `run_agent_backtest(cfg, hour_start, hour_end)` que executa a simulação candle a candle.
- **Integridade (v5):** `intrabar_conservador=True` assume stop antes de BE/alvo no mesmo candle; `tick_value` vem de `contracts.py`; loader valida/deduplica/ordena; `validar_csv.py` audita o CSV; `walk_forward.py` mede out-of-sample.
- **Perfis:** `conservador_55` (min_score 0.55), `equilibrado_50` (0.50, padrão atual), `assertivo_45` (0.45) — cada um ajusta `min_score`, `partial_at`, `trail_at`, `fib_alvo`, etc.
- **Saída:** `logs/relatorio_<perfil>.txt` com resumo, tabela dia a dia e tabela de acumulado.

### 2. Mapa completo de arquivos e scripts
### 3. Configuração padrão do motor

| Parâmetro | Valor | Por quê |
|-----------|-------|---------|
| `lookback` | 20 candles | Canal dos últimos 20 candles M15 |
| `atr_min` / `atr_max` | 250–3000 pts | Filtra ruído / canal |
| `min_score` | 0.45 (base) → **0.55** no `conservador_55`, **0.50** no `equilibrado_50` | Só entra setups acima do score do perfil |
| `partial_at` | 0.618 (conservador) / 0.50 (equilibrado) / 0.382 (assertivo) | BE parcial aos +X R |
| `trail_at` | 0.8 | Trailing começa aos +0.8R |
| `fib_alvo` | 1.618 | Alvo extensão 161.8% R |
| `fib_alvo2` | 2.0 | Alvo 200% R |
| `volume` | **1** (pode subir) | Contratos por trade |
| `stop_diario` | 250 pts (R$ 50) | Piso diário |
| `meta_diaria` | 500 pts (R$ 100) | Teto de segurança |

### 4. Perfis disponíveis
- `dolar_conservador`: min_score 0.55, meta 500, stop 250
- `dolar_assertivo`: mais agressivo
- `dolar_equilibrado`: menos conservador


#### 📁 Raiz do projeto
| Arquivo | O que é |
|---------|---------|
| `README.md` | Documento principal — leia primeiro. |
| `LICENSE` | Licença MIT. |
| `.gitignore` | Ignora `logs/`, `data/*.csv`, tokens e backups. |
| `.gitattributes` | Normaliza fins de linha (LF; `.bat` em CRLF). |

#### 📁 `config/`
| Arquivo | O que é |
|---------|---------|
| `ia_supervisor.json` | Diretivas da IA supervisora: `modo`, `vetar_direcao`, `max_trades_dia`, `fator_volume`. |
| `auto_trader.json` | Config do vigilante autônomo (token da IA, perfil, risco). **Contém token — não commitar!** |
| `auto_trader.example.json` | Template do vigilante (sem token). |
| `eventos_alto_impacto.json` | Calendário de eventos (gerado por `atualizar_eventos.py`; fontes API ou regras `aprox`). |
| `feriados_b3.json` | Feriados/dias sem pregão B3 (gerado por `atualizar_eventos.py --feriados`). |
| `cline_mcp_settings.example.json` | Template MCP para Cline. |

#### 📁 `data/` (gitignored)
| Arquivo | O que é |
|---------|---------|
| `WIN$N_M15.csv` | Candles M15 do proxy ^BVSP (gerado pelo downloader). |
| `_dl_dolar_yahoo.csv` | Candles M15 do Dólar (BRL=X) baixados via Yahoo. |
| `_10d_dolar.csv` | Candles M15 do Dólar (10 dias). |
| `_10d_dolar_scale.csv` | Versão escalada ×100k do dólar. |
| `_10d_bvsp.csv` | Candles M15 do Ibovespa (10 dias). |

#### 📁 `docs/`
| Arquivo | O que é |
|---------|---------|
| `SETUP_MT5_MCP.md` | Como conectar MT5 demo + MCP + Cline. |
| `SISTEMA_AUTONOMO.md` | Guia do `auto_trader.py` (vigilante). |

#### 📁 `logs/` (gitignored)
| Arquivo | O que é |
|---------|---------|
| `relatorio_<perfil>.txt` | Relatório de backtest. |
| `memos_ia.json` | Decisões do agente (para IA auditar). |
| `auto_trader.log` | Log do vigilante. |
| `auto_trader_state.json` | Estado do vigilante. |