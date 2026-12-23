# 🤖 MCP-FIBORANGE — Agente Inteligente de Trading FIBORANGE para a B3

Sistema de **trading algorítmico e autônomo** que implementa a metodologia **FIBORANGE (Fibonacci + Matemática)** no **Mini Índice (WIN)** da B3. O projeto é um "cérebro duplo": um **agente mecânico** (Python puro, sem dependências) executa regras objetivas de canal, gatilho e gestão de risco, enquanto uma **IA supervisora** (ex.: Cline/Claude) decide o macro e pode intervir em tempo real.

> **Leia este README inteiro antes de mexer no código.** Ele documenta o que cada arquivo faz, a lógica exata de cada camada de decisão, os 3 perfis de risco e os resultados obtidos — para que qualquer pessoa (ou IA) consiga rodar, entender e evoluir o projeto.

---

## 🎯 O que a estratégia faz (resumo)

| Regra | Valor |
|---|---|
| Ativo | Mini Índice B3 — **WIN$N** (proxy de testes: Ibovespa ^BVSP) |
| Timeframe | **M15** (candles de 15 minutos) |
| Regime de trading | **Intraday** (abre e fecha no mesmo dia, sai até 17:00) |
| Entrada | **Rompimento** do canal + **recuo de Fibonacci 38,2%** |
| Alvo 1 | Extensão de Fibonacci **161,8%** do risco (perfil padrão) |
| Alvo 2 | Extensão de Fibonacci **261,8%** do risco (perfil padrão) |
| Stop | 40% do canal, **capado em R$ 50/dia** (250 pts @ R$ 0,20/pt) |
| Meta diária | **R$ 100/dia** (500 pts) — bateu, fecha o dia |
| Stop semanal | **R$ 100/semana** (500 pts) — proteção semanal |
| Volume | 1 contrato (conta pequena) |
| Custos | 9 pts por round-trip (spread + corretagem + emolumentos) |
| Dependências | **NENHUMA** — só biblioteca padrão do Python ≥ 3.11 |

---

## 🧠 Arquitetura: "Cérebro duplo" (Agente + IA Supervisora)

```
┌────────────────────────────────────────────────────────────────────┐
│  IA SUPERVISORA (Cline/Claude — você ou outro agente)              │
│                                                                    │
│  • Lê notícias (RSS), calendário econômico, contexto macro         │
│  • Decide o MACRO: "hoje opero?" "compro ou vendo?" "quanto risco?"│
│  • Escreve diretivas em:  config/ia_supervisor.json                │
│        modo: ativo | pausado | conservador                         │
│        vetar_direcao: ["SELL"]      ← proíbe vendas (ex.: notícia) │
│        max_trades_dia: 1            ← limita operações por dia     │
│        fator_volume: 0.5            ← reduz risco pela metade      │
│  • Revisa o MEMO gerado pelo agente (logs/memos_ia.json)           │
└───────────────────────────────┬────────────────────────────────────┘
                                │ config/ia_supervisor.json (único contrato)
┌───────────────────────────────▼────────────────────────────────────┐
│  AGENTE AUTÔNOMO (agent_fiborange.py — 100% mecânico, sem emoção)    │
│                                                                    │
│  7 CAMADAS DE DECISÃO (todas precisam passar):                     │
│    1. SESSÃO      → toros horários da B3 permitem entrada?         │
│    2. VOLATILIDADE→ o canal está em faixa saudável (250–3000 pts)? │
│    3. NOTÍCIAS    → estamos fora do blackout de eventos?           │
│    4. GATILHO     → rompimento com score ≥ 0,45?                   │
│    5. TENDÊNCIA   → rompimento a favor da tendência do dia?        │
│    6. PULLBACK    → houve recuo de 38,2% (entrada melhor)?         │
│    7. IA          → a supervisora autorizou esta operação?         │
│                                                                    │
│  Gestão de posição: parcial 50%, BE com buffer, trailing,          │
│  alvos escalonados, saída por tempo/fim de dia.                    │
│  Gera MEMO com o PORQUÊ de cada decisão.                           │
└────────────────────────────────────────────────────────────────────┘
```

### Como o "cérebro duplo" conversa

1. **IA → Agente:** um único arquivo `config/ia_supervisor.json` com as diretivas. O agente relê a cada decisão.
2. **Agente → IA:** `logs/memos_ia.json` (JSON Lines) com cada ação tomada e o motivo. A IA audita e ajusta as diretivas — **ciclo de feedback contínuo**.
3. O agente **nunca** decide macro (não lê notícia); a IA **nunca** executa ordem (não calcula canal). Cada um faz seu papel.
---

## ⚙️ Configuração do agente (`AgentConfig` em `agent_fiborange.py`)

Todos os parâmetros da estratégia estão centralizados no `@dataclass AgentConfig`. Entenda cada um:

### 📐 Canal & gatilho
| Parâmetro | Default | Significado |
|---|---|---|
| `lookback` | 20 | candles M15 usados para calcular o canal (máx–mín) |
| `atr_min` | 250 pts | canal mínimo — abaixo disso é ruído, não opera |
| `atr_max` | 3000 pts | canal máximo — acima disso é risco, não opera |
| `min_score` | 0.45 | score mínimo do rompimento (corpo do candle / canal) |
| `stop_pct` | 0.40 | stop = 40% do canal (risco real por trade) |
| `filtro_tendencia` | True | só entra em rompimento a favor da tendência do dia |
| `confirmar_gatilho` | True | exige confirmação no candle seguinte ao rompimento |
| `fib_pullback` | True | espera recuo de 38,2% do candle de rompimento |
| `fib_nivel` | 0.382 | nível do recuo Fibonacci |
| `fib_espera` | 3 | candles máximos esperando o recuo ocorrer |

### 🎯 Alvos & gestão de posição (em múltiplos de R = risco do trade)
| Parâmetro | Default | Significado |
|---|---|---|
| `partial_at` | 0.618 | parcial de 50% aos +0,618R |
| `partial_ratio` | 0.50 | fração do volume fechada na parcial |
| `be_buffer` | 0.236 | BE (break-even) trava em entrada + 0,236R |
| `trail_at` | 1.0 | trailing stop ativa aos +1R |
| `trail_dist` | 0.382 | distância do trailing (0,382R) |
| `fib_alvo` | 1.618 | alvo 1 = extensão 161,8% de R |
| `fib_alvo2` | 2.618 | alvo 2 = extensão 261,8% de R |
| `protetor_at` | 0.5 | protege lucro após +0,5R |
| `protetor_saida` | 0.1 | sai se recuar para +0,1R |

### 💰 Risco, custos & limites
| Parâmetro | Default | Significado |
|---|---|---|
| `volume` | 1 | contratos por trade |
| `custo_pts` | 9.0 | custo round-trip em pontos (spread+corretagem+emol) |
| `stop_diario` | 250 pts | = R$ 50/dia (250 × R$ 0,20) |
| `meta_diaria` | 500 pts | = R$ 100/dia — atingiu, para o dia |
| `stop_semanal` | 500 pts | = R$ 100/semana — proteção semanal |

### 🕐 Toros horários da B3 (`SESSOES_B3`)
| Horário | Entrada? | Motivo |
|---|---|---|
| 09:00–09:30 | ❌ | leilão de abertura, spread alto |
| 09:30–11:30 | ✅ | Janela 1 — Europa + fluxo forte |
| 11:30–13:00 | ❌ | almoço — liquidez baixa, chop |
| 13:00–14:00 | ❌ | transição — aguardar definição |
| 14:00–16:30 | ✅ | Janela 2 — abertura EUA, maior volume |
| 16:30–17:25 | ❌ | ajustes de fechamento |

**Fecho da sessão:** toda posição aberta fecha às **17:00** (intraday obrigatório).

---

## 🎭 Os 3 perfis de risco (`PERFIS` em `agent_fiborange.py`)

O motor tem 3 perfis pré-configurados (com aliases explícitos do `min_score`) — escolha com `--perfil <nome>`. Risco e limites continuam R$ 50/R$ 100:

| Parâmetro | `conservador` / `conservador_55` | `assertivo` / `assertivo_45` | `equilibrado` / `equilibrado_50` |
|---|---|---|---|
| **min_score** | **0,55** | **0,45** | **0,50** |
| Parcial (50%) aos | +0,618R | **+0,382R** | +0,50R |
| BE (buffer) aos | +0,236R | +0,236R | +0,236R |
| Trailing inicia aos | +1,0R | **+0,618R** | +0,80R |
| Distância do trailing | 0,382R | **+0,618R** (folgado) | 0,50R |
| **Alvo 1** | 161,8%R | **261,8%R** | 200%R |
| **Alvo 2** | 261,8%R | **423,6%R** | 323,6%R |
| Protetor sai se recuar a | +0,1R | +0,1R | +0,15R |
| Filosofia | sai cedo, garante lucro pequeno | **deixa o vencedor correr** | meio-termo |

> **Perfil padrão atual do `auto_trader`:** `equilibrado_50` (min_score 0,50, alvo 200%R).
> O `assertivo` continua disponível para quem quer deixar o vencedor correr (alvo 261,8%R) com `min_score` 0,45.
>
> **Importante (volume=1):** `int(1 × 0,5) = 0`, então a “parcial” não fecha contrato; com 1 contrato o que atua é o **BE lock** em `+0,236R` após tocar `+partial_at`. Para parcial real use `volume >= 2` (ou trate como estratégia de BE lock). A partir da v5 o backtest usa `intrabar_conservador=True`: se o candle tocou o stop antes/depois do BE, assume o cenário pessimista.

### 🔬 Ordem dos eventos dentro do candle (`intrabar_modo`, v7)

Com M15 não se sabe se o preço subiu antes de cair **dentro do mesmo candle**. O `intrabar_modo` decide como resolver quando stop e nível de BE são tocados no mesmo candle:

| Modo | Regra |
|---|---|
| `cons` (padrão) | assume o **stop primeiro** (pior caso, honesto) |
| `cor` | heurística pela cor do candle: alta → fundo antes do topo |
| `m5` | usa candles **M5 reais** (`data/BVSP_M5.csv`) como oráculo; candle não resolvido → conservador |
| `m1` | usa **M1** (`data/BVSP_M1.csv`) como oráculo mais fino, com fallback no M5 |

Disponível via `--intrabar cons|cor|m5|m1` no `relatorio_janela.py` e no `backtest_diario.py`. `intrabar_conservador=False` continua forçando o cenário otimista (só para comparação).

> **Amostragem (60d, perfil 50):** `cons` → +R$ 811,75 (27W/6L); `cor` e `m5` → +R$ 1.182,55 (33W/0L). Nos 6 losses, o M5 mostra que o extremo a favor veio antes do stop no mesmo candle. A heurística `cor` concorda com o oráculo M5 em 90,6% dos candles. O `m5` é evidência de 5 em 5 min — ainda não é tick.
>
> **Escopo:** o `intrabar_modo` vale para backtest/relatórios (gestão de posição do motor). O `auto_trader` ao vivo faz a mesma proteção progressiva (BE/trailing/protetor via `modify_position` no mock), mas sempre na ordem conservadora — o M5/M1 não é atualizado dentro do loop.

---

## 📊 Fontes de dados

### Proxy de testes: Ibovespa (^BVSP) via Yahoo Finance
```bash
python scripts/baixar_dados_yahoo.py --range 60d
```
- Baixa candles **M15 reais** do Ibovespa (a base do WIN) usando a API JSON do Yahoo — **só stdlib** (urllib, sem pandas/numpy).
- Salva em `data/WIN$N_M15.csv` no formato `time,open,high,low,close,volume`.
- O Yahoo limita intraday a **~60 dias** (por isso o backtest usa 60d).

### Candles M5 e M1 (para o `intrabar_modo="m5"` / `"m1"`)
```bash
python scripts/baixar_dados_yahoo.py --interval 5m --range 60d --saida data/BVSP_M5.csv
python scripts/baixar_dados_yahoo.py --interval 1m --range 7d --saida data/BVSP_M1.csv
```
- Os candles menores dentro de cada candle M15 dizem qual extremo (topo/fundo) veio primeiro, resolvendo os casos em que stop e BE são tocados no mesmo candle M15.
- M5 cobre ~60 dias; M1 só ~7 dias no Yahoo (limite da fonte) — o M1 sobrescreve o M5 onde existir.
- Sem os arquivos (ou com `MOCK_M5_CSV`/`MOCK_M1_CSV` apontando para outro caminho), o motor cai no modo conservador.

### Dados reais do WIN (MT5) — para uso em produção
- Exporte do MetaTrader 5 (`Arquivo → Salvar como → CSV`), símbolo `WIN$N`.
- Substitua `data/WIN$N_M15.csv`. O motor lê automaticamente o mesmo formato.
- O arquivo `docs/SETUP_MT5_MCP.md` explica como conectar o MT5 real via MCP.

### Calendário de eventos e feriados B3
```bash
python scripts/atualizar_eventos.py --dias 30
python scripts/atualizar_eventos.py --de 2026-12-22 --ate 2027-03-31 --provedor regras
python scripts/atualizar_eventos.py --de 2026-01-01 --ate 2027-12-31 --provedor regras --feriados
```
- **Provedores automáticos:** `TRADING_ECONOMICS_KEY`, `FINNHUB_KEY`/`FINNHUB_API_KEY` ou `FMP_API_KEY` (via env). Filtra Brasil/EUA e impacto alto, converte para horário B3 e grava `config/eventos_alto_impacto.json`.
- **Fallback sem chave (`--provedor regras`):** gera aproximações de Payroll (1ª sexta), CPI EUA (~dia 12), IPCA (~dia 10) e FOMC 2026, marcadas com `"aprox": true`.
- **Feriados B3:** `--feriados` gera `config/feriados_b3.json` (feriados nacionais + Carnaval/Paixão/Corpus Christi calculados pela Páscoa + vésperas 24/12 e 31/12). O motor e o `auto_trader` bloqueiam esses dias.
- O `auto_trader` também aceita `buscar_noticias()` (RSS) como camada extra de contexto macro para a IA.
---

## 🚀 Como rodar (guia passo a passo)

> Requisito: **Python ≥ 3.11** em qualquer SO. **Nada para instalar** (`pip` não é usado).

### Passo 1 — Clone e baixe os dados
```bash
git clone https://github.com/maykonlong/MCP-FIBORANGE.git
cd MCP-FIBORANGE
python scripts/baixar_dados_yahoo.py --range 60d   # gera data/WIN$N_M15.csv
```

### Passo 2 — Backtest completo
```bash
python scripts/relatorio_acumulado.py --perfil assertivo   # relatório completo 60d
python scripts/relatorio_janela.py --dias 10               # últimos 10 dias úteis (padrão: equilibrado_50)
```
`relatorio_acumulado.py` gera `logs/relatorio_<perfil>.txt` com resumo geral, tabela **dia a dia** (entrada/saída, pts, R$, motivo, resultado, MFE) e tabela de **acumulado**. `relatorio_janela.py` mostra a janela recente (incluindo dias sem trade), drawdown e detalhe dos trades.

### Passo 3 — Teste rápido no terminal
```bash
python scripts/backtest_diario.py --perfil assertivo          # resumo do dia
python scripts/backtest_agent.py                              # compara janelas horárias
python scripts/comparar_custos.py --perfil assertivo          # sensibilidade a taxas
python scripts/comparar_limites.py                            # cenários de risco
```

### Passo 4 — IA supervisora (demo)
```bash
python scripts/ia_supervisor.py --demo      # mostra veto/pausa/limite em ação
python scripts/agent_fiborange.py --noticias  # baixa manchetes macro ao vivo (RSS)
```

### Passo 5 — Selftest do motor
```bash
python scripts/agent_fiborange.py --selftest   # roda o engine sobre os dados carregados
```

---

## 🤖 Modo Autônomo (`auto_trader.py`) — o vigilante de pregão

Além do **Modo MCP** (um cliente/Cline conecta direto no `mock_fiborange_mcp.py`
via stdio), o projeto tem um **Modo Sistema**: o `auto_trader.py` roda sozinho
durante o horário da B3, atualiza dados, detecta o gatilho FIBORANGE, consulta
uma IA real (Anthropic/OpenAI) via API e executa em conta demo (mock).

```bash
cd scripts
python auto_trader.py --setup        # configura 1 vez (perfil, token, dados, risco)
python auto_trader.py --run          # inicia o vigilante (Ctrl+C ou --stop para parar)
python auto_trader.py --status       # mostra estado, PnL, posições e saldo
python auto_trader.py --stop         # para com segurança (próximo ciclo)
python auto_trader.py --selftest     # valida config/IA/dados sem operar
```

- **Token para a IA:** Claude → https://console.anthropic.com · GPT → https://platform.openai.com · OpenRouter (padrão atual) → https://openrouter.ai/keys
- O token fica em `config/auto_trader.json` (**gitignored — não commitar**).
- Guia completo: [`docs/SISTEMA_AUTONOMO.md`](docs/SISTEMA_AUTONOMO.md).

### Loop vigilante (resumo)
```
a cada check_segundos (na janela 09:30–16:30, seg–sex):
  atualiza dados → gerencia posição (stop/alvo/BE/trailing/protetor) → circuit breakers (meta/stop)
  → detecta sinal (canal+score+tendência+blackout) → consulta IA → abre ordem no mock
```
Estado em `logs/auto_trader_state.json` · log em `logs/auto_trader.log` · memos em `logs/memos_ia.json`.

### Diferença entre os dois modos

| | **Modo MCP** | **Modo Sistema (autônomo)** |
|---|---|---|
| Quem opera | Cliente/Cline via `mock_fiborange_mcp.py` (stdio, JSON-RPC) | `auto_trader.py --run` roda sozinho |
| Config | `config/cline_mcp_settings.example.json` | `config/auto_trader.json` (`--setup`) |
| IA | Cline/agente decide o macro interativo | `auto_trader.py` chama a IA via API real automaticamente |
| Uso | Você (ou outro agente) conduz | Você configura e deixa operando o pregão |

---

## 📁 Estrutura do projeto (o que cada arquivo faz)

```
MCP-FIBORANGE/
├── README.md                              ← este documento
├── LICENSE                                ← MIT
├── .gitattributes                         ← normaliza LF/CRLF
├── .gitignore                             ← ignora logs/, data/*.csv, token e backups
├── config/
│   ├── cline_mcp_settings.example.json    ← template de conexão MCP para o Cline
│   ├── eventos_alto_impacto.json          ← calendário de eventos (EDITE com os reais!)
│   ├── ia_supervisor.json                 ← diretivas da IA (contrato IA→Agente)
│   └── auto_trader.example.json           ← template do vigilante (SEM token)
├── docs/
│   ├── SETUP_MT5_MCP.md                   ← passo a passo de conexão MT5 real
│   └── SISTEMA_AUTONOMO.md                ← guia completo do modo Vigilante
├── data/                                  ← (gitignored) CSVs de mercado
│   └── WIN$N_M15.csv                      ← candles M15 (gerado pelo downloader)
├── logs/                                  ← (gitignored) relatórios e memos
│   ├── relatorio_<perfil>.txt             ← relatórios de backtest
│   └── memos_ia.json                      ← decisões do agente (para a IA auditar)
└── scripts/
    ├── agent_fiborange.py                 ← ⭐ MOTOR: regras, perfis, backtest
    ├── agent_fiborange_dolar.py           ← variante para Dólar (BRL=X ×100k)
    ├── contracts.py                       ← tick value/custos por símbolo (WIN, BRL=X)
    ├── auto_trader.py                     ← 🤖 VIGILANTE autônomo (loop + IA via API)
    ├── mock_fiborange_mcp.py              ← dados + simulação de conta (MCP mock)
    ├── ia_supervisor.py                   ← camada de IA (diretivas + memo)
    ├── baixar_dados_yahoo.py              ← download M15 do ^BVSP (Yahoo)
    ├── tradingview_csv.py                 ← importador de CSV do TradingView/MT5
    ├── atualizar_eventos.py               ← calendário (TE/Finnhub/FMP/regras) + feriados B3
    ├── validar_csv.py                     ← valida/limpa CSV (dedupe, grid M15, OHLC)
    ├── walk_forward.py                    ← validação out-of-sample cronológica
    ├── relatorio_janela.py                ← 👉 relatório dos últimos N dias úteis
    ├── relatorio_trades.py                ← relatório tabular de trades (--ponto-real)
    ├── relatorio_acumulado.py             ← relatório completo + acumulado
    ├── relatorio_20dias*.py               ← quadros de 20 dias (WIN e Dólar)
    ├── analise_dia.py / analise_semana.py / analise_perdas.py
    ├── backtest_diario.py                 ← relatório dia a dia resumido
    ├── backtest_agent.py                  ← compara desempenho por janela horária
    ├── backtest_fiborange.py              ← backtest básico da metodologia
    ├── validar_60d.py / test_min_score.py ← validação de perfis e min_score
    ├── comparar_custos.py                 ← sensibilidade a custos/taxas
    ├── comparar_limites.py                ← cenários de stop/meta
    ├── validate_mt5_mcp.py                ← valida conexão MCP do MT5 (fase 2)
    ├── debug_gatilho.py                   ← diagnostica o porquê de cada entrada
    └── start/stop/status_trader.bat       ← atalhos Windows do vigilante
├── tests/
│   └── test_fiborange.py                  ← testes unitários (unittest/stdlib)
├── config.html                            ← gerador HTML de config do auto_trader
└── .github/workflows/ci.yml               ← CI (compileall + unittest)
```

---

## 📊 Resultados do backtest

> **v5 (22/12/2026):** resultados recalculados com **`intrabar_conservador=True`** (pessimista) e métricas completas (WIN/LOSS por motivo, Profit Factor, Expectancy em R). Os números antigos de “100% WIN” usavam a hipótese otimista intrabar e foram removidos.

### Últimos 10 dias úteis (01–09/12/2026 · WIN proxy ^BVSP · 1 contrato)
> Dados até **09/12/2026** (`data/WIN$N_M15.csv`). Gerado por `python scripts/relatorio_janela.py --dias 10 --perfil <perfil>`.

| Perfil | Trades | WIN/LOSS | Pontos | R$ líquido | PF | Expectancy |
|---|---|---|---|---|---|---|
| `conservador_55` | 3 | 2/1 | −159,0 | **−R$ 31,80** | 0,39 | −0,21R |
| `equilibrado_50` | 4 | 3/1 | −109,0 | **−R$ 21,80** | 0,58 | −0,11R |
| `assertivo_45` | 6 | 5/1 | −9,0 | **−R$ 1,80** | 0,97 | −0,01R |

Destaque negativo: `01/12 11:15 SELL stop −259 pts (−R$ 51,80)` — antes, no modo otimista, o mesmo candle virava `be` e era contado como WIN. Os demais trades saíram em `be` (+R$ 10 cada). No período completo disponível do WIN (09/11–09/12): conservador **5W/2L +R$ 15,50**, eq50 **8W/3L +R$ 101,00**, assertivo45 **12W/3L +R$ 339,17**.

### Período ~60 dias (proxy ^BVSP · 1 contrato · modo conservador)
> Dados `data/IBOV_M15.csv` (08/09 → 03/12/2026). Todos os perfis com `intrabar_conservador=True`.

| Perfil | Trades | WIN/LOSS | R$ líquido | Profit Factor | Expectancy |
|---|---|---|---|---|---|
| `conservador_55` | 31 | 25/6 | +R$ 1.044,80 | 4,36 | +0,67R |
| `equilibrado_50` | 36 | 29/7 | +R$ 1.338,60 | 4,69 | +0,74R |
| `assertivo_45` | 39 | 32/7 | +R$ 1.675,92 | 5,62 | +0,86R |

**Walk-forward (treino set–out, teste out–nov/dez):** `python scripts/walk_forward.py --csv data/IBOV_M15.csv` escolheu `min_score=0.45` no treino (R$ +1.103,00) e entregou **R$ +415,60 no teste out-of-sample** (PF 3,67, expectancy +0,52R) — ainda positivo, mas com expectativa bem menor que o in-sample, como esperado.

**Dados:** `validar_csv.py` encontrou 1 candle fora do grid M15 no `WIN$N_M15.csv` (16:18); o loader ignora linhas inválidas, deduplica e ordena. O volume do proxy Yahoo é 0 — use CSV real do MT5 para volume/tick volume.

### Sensibilidade a custos (use `comparar_custos.py`)

### Por que há mais dias "sem trade" do que trades?
A estratégia é **seletiva por design**: dos ~60 dias úteis, a maioria é pulada por algum filtro
(sessão errada, volatilidade fora da faixa, sem pullback, evento de notícia, limite diário já batido,
ou veto da IA). **Não operar em dia ruim é parte da rentabilidade** — só entram setups FIBORANGE limpos.

### Sensibilidade a custos
```bash
python scripts/comparar_custos.py --perfil equilibrado_50
python scripts/comparar_limites.py
```
> Os resultados mudam conforme custo/slippage e com o modo intrabar conservador; rode os scripts com seu CSV real do MT5 antes de qualquer decisão.
---

## 🔍 Fluxo lógico do engine (dentro de `run_agent_backtest`)

Para cada candle M15, na ordem exata:

```
para cada candle i:
  1. hora no tóro B3 com entrada liberada?        ── senão: skip 'sessao'
  2. canal (máx-mín dos últimos `lookback` candles)
     dentro de [atr_min, atr_max]?                ── senão: skip 'volatilidade'
  3. candle fora do blackout de eventos?          ── senão: skip 'blackout'
  4. houve rompimento do canal + score ≥ min_score?── senão: skip 'score'
  5. rompimento a favor da tendência do dia?      ── senão: skip 'tendencia'
  6. (se fib_pullback) preço recuou 38,2% dentro de
     `fib_espera` candles?                         ── senão: skip 'fib_sem_pullback'
  7. IA autoriza (modo/veto/limite de trades)?    ── senão: skip 'ia_*'
  ─────────────────────────────────────────────────────────
  abre posição BUY/SELL com:
     stop = entrada ± R     (R = min(40% do canal, 250 pts))
     alvo1/alvo2 = entrada ± fib_alvo*R / fib_alvo2*R
  enquanto posição aberta (candle a candle):
     • BE/parcial intrabar: se o candle tocou +partial_at*R,
       fecha a parcial (50% se volume>=2; com volume=1 é BE lock)
       e sobe o stop para +be_buffer*R. No modo padrão v5
       (intrabar_conservador=True) o stop atual é checado ANTES
       da promoção no mesmo candle (cenário pessimista).
     • trailing: se mfe ≥ trail_at*R, stop segue o preço
       mantendo `trail_dist` de folga
     • alvo1: fecha tudo (ou parte) em fib_alvo*R
     • alvo2: se atingir, fecha o restante em fib_alvo2*R
     • fim do dia (próximo candle de outra data): fecha no fecho
     • hora ≥ 17:00: fecha (saída por tempo)
     • protetor: após +0,5R, se recuar a +0,1R, sai
  registra trade + memo
limites de dia/semana (stop_diario/meta_diaria/stop_semanal)
  encerram novas entradas quando atingidos
```

**Conceitos-chave que aparecem no relatório:**

| Termo | Significado |
|---|---|
| `R` | risco do trade em pontos (stop) |
| `MFE` | *Maximum Favorable Excursion* — quanto a posição chegou a ficar no lucro |
| `MAE` | *Maximum Adverse Excursion* — quanto chegou a ficar no prejuízo |
| `be` | saiu no break-even (lucro mínimo garantido pelo BE antecipado) |
| `alvo1` / `alvo2` | saiu batendo o alvo de Fibonacci |
| `trailing` | saiu pelo trailing stop |
| `tempo` / `fim_dia` | saída forçada intraday |
| `WIN` / `LOSS` | resultado do trade (lucro/prejuízo) |

---

## 🤖 Guia para IAs (Cline, Claude, Codex, etc.)

Se você é um modelo de IA recebendo este repositório, aqui está o resumo executivo:

1. **Arquitetura:** `agent_fiborange.py` é o motor mecânico (regras → decisões → backtest). `ia_supervisor.py` é o "cérebro macro" que lê `config/ia_supervisor.json` e decide intervir. `mock_fiborange_mcp.py` fornece os dados (ou lê `data/WIN$N_M15.csv`) e o contrato MCP.
2. **Para rodar um backtest:** `python scripts/relatorio_acumulado.py --perfil assertivo` → leia `logs/relatorio_assertivo.txt`.
3. **Para intervir como IA supervisora:** edite `config/ia_supervisor.json` (modo, veto de direção, limite de trades, fator de volume). O agente respeita na próxima execução.
4. **Para adicionar um novo perfil:** copie `perfil_equilibrado()` em `agent_fiborange.py`, ajuste alvos/trailing e registre em `PERFIS`.
5. **Regra de ouro:** mantenha **100% stdlib** (sem pip). É uma feature: qualquer máquina com Python roda.
6. **Não suba `data/` nem `logs/` ao GitHub** (estão no `.gitignore` — são regeneráveis).

### Como ler um relatório de backtest (`logs/relatorio_assertivo.txt`)
```
RELATORIO COMPLETO — AGENTE FIBORANGE (ASSERTIVO)
Periodo: 2026-09-01 10:00 -> 2026-11-27 11:30 (1654 candles M15)

### TABELA DIA A DIA (entrada -> saida) ###
Dia            Hr Lado     Entrada      Saida       Pts       R$ Motivo    Res       MFE
2026-11-25  10:00 SELL    164808.2   164153.7    +645.5   +129.10 alvo1     WIN    +766.1
                              DIA:     +645.5   +129.10  >>> META DIARIA
```
- **Dia:** data do gatilho. **Hr:** hora da entrada. **Lado:** BUY/SELL.
- **Entrada/Saída:** preços (proxy do WIN). **Pts/R$:** resultado do trade (já com custo de 9 pts).
- **Motivo:** como saiu (`be`, `alvo1`, `trailing`, `tempo`...). **Res:** WIN/LOSS.
- **MFE:** melhor ponto do trade (quanto o preço chegou a favor).
- **`>>> META DIARIA`:** o dia atingiu os R$ 100 e encerrou as operações.

### Como ler a tabela de ACUMULADO
```
Dia            Pts dia     R$ dia     Pts acum    R$ acum
2026-11-25     +395.5      +79.10     +5100.0    +1020.00
```
É a linha de **equity**: ponto a ponto do saldo (pts e reais) após cada dia. O acumulado final é o resultado total do período (exemplo ilustrativo; os números atuais estão na seção de resultados v5).
---

## 🔌 Integração MCP e MetaTrader 5 (fase 2 — trading real)

O projeto está preparado para evoluir do **backtest** para o **pregão real** usando o servidor **MCP nativo do MetaTrader 5**:

- `mock_fiborange_mcp.py` — **simula** o servidor MCP (mesmo protocolo, sem precisar do MT5). É o que permite testar tudo offline.
- `validate_mt5_mcp.py` — valida a conexão com o **MT5 real** na porta 22346.
- `config/cline_mcp_settings.example.json` — template para conectar o Cline ao MT5.
- `docs/SETUP_MT5_MCP.md` — passo a passo completo.

> ⚠️ **Importante:** o envio de ordens reais é uma funcionalidade **futura**. Até lá, tudo roda em modo simulação/backtest. **Comece sempre em conta DEMO.**

### Segurança operacional (v5)
- `seguranca.exigir_dados_frescos` (padrão `true`): bloqueia ciclos com candles atrasados (`max_idade_minutos`, padrão 60) em fontes ao vivo.
- `seguranca.lock_instancia` (padrão `true`): lock com PID em `logs/.auto_trader.lock` evita dois vigilantes simultâneos.
- Estado gravado de forma atômica (`tmp + replace`).
- API key pode vir da variável de ambiente (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.) em vez do JSON.
- `contracts.py` centraliza tick value/custos por símbolo (`WIN$N` R$ 0,20/pt; `BRL=X` ×100k R$ 0,10/pt no mini).

---

## 🛡️ Segurança e avisos importantes

1. **Comece sempre em conta DEMO.** Envio de ordens reais apenas após validação completa e com supervisão.
2. **Risco controlado por design:** stop R$ 50/dia, meta R$ 100/dia, 1 contrato, no máx. 1–2 trades/dia (configurável pela IA).
3. Os resultados usam **^BVSP como proxy do WIN** (dados Yahoo, ~60 dias, sem volume real de contratos). **Valide com CSV real do MT5** antes de decisões financeiras.
4. **Isto não é recomendação de investimento.** Trading envolve risco de perda de capital.
5. `data/*.csv` e `logs/` **não** estão no repositório (regeneráveis). Se quiser versioná-los, ajuste o `.gitignore`.
6. Nunca commite tokens/segredos (`.env`, `cline_mcp_settings.json` real com token).

---

## 🗺️ Roadmap / próximas fases

| Fase | Descrição | Status |
|---|---|---|
| 1 | Motor FIBORANGE + backtest dia a dia + perfis | ✅ concluído |
| 2 | IA supervisora com diretivas e memo (ciclo de feedback) | ✅ concluído |
| 3 | Downloader de dados reais (Yahoo) + sensibilidade a custos | ✅ concluído |
| 4 | Backtest definitivo com **WIN$N real** (CSV do MT5) | 🔜 próximo |
| 5 | Conexão MCP com MT5 real + execução demo | 🔜 |
| 6 | EA MQL5 espelhando as regras no Strategy Tester | 🔜 |
| 7 | Vigilante de pregão (loop nas janelas da B3) — `auto_trader.py` | ✅ concluído |
| 8 | CI (GitHub Actions) com `compileall` + testes unitários a cada push | ✅ concluído |
| 9 | Integridade do backtest (intrabar conservador, métricas, walk-forward, validador CSV) | ✅ concluído |
| 10 | Testes de integração com CSV real do MT5 / Strategy Tester | 🔜 |

---

## 🧪 Testes e CI

```bash
python -m compileall -q scripts tests
python -m unittest discover -s tests -v
```

A suíte usa apenas `unittest` (stdlib) e cobre perfis/min_score, regras de sessão/blackout/score, backtest sintético, isolamento do memo, CLI do Dólar e relatórios. O workflow `.github/workflows/ci.yml` roda em Python 3.11 e 3.12 a cada push/PR.

---

## 🤝 Como contribuir

1. **Mantenha 100% stdlib** — é uma decisão de arquitetura (roda em qualquer máquina).
2. **Teste antes:** `python -m unittest discover -s tests -v` + `python scripts/agent_fiborange.py --selftest`.
3. **Documente:** se adicionar parâmetro, explique no README (é o contrato de entendimento).
4. Abra **issues** para bugs e **PRs** para melhorias.

---

## 📜 Changelog

- **v7 (22/12/2026):** ordem intrabar configurável — `intrabar_modo` (`cons`/`cor`/`m5`/`m1`) no motor, oráculos M5 e M1 (`construir_oracle_m5`, `construir_oracle_m1`, `MOCK_M5_CSV`/`MOCK_M1_CSV`), flags `--intrabar` nos relatórios e `--saida` no downloader. Amostragem 60d: +R$ 811,75 (cons) vs +R$ 1.182,55 (m5) no perfil 50.
- **v6 (22/12/2026):** calendário dinâmico — `atualizar_eventos.py` (Trading Economics/Finnhub/FMP via env com fallback por regras aproximadas), feriados B3 calculados (`config/feriados_b3.json`) e bloqueio de feriados no motor/auto_trader.
- **v5 (22/12/2026):** integridade do backtest — `intrabar_conservador=True` (pessimista), aviso/parcial com volume=1, filtro de fim de semana, blackout pré-evento, tick value por contrato (`contracts.py`), métricas por motivo/PF/expectancy em R, pré-computação de timestamps no loop; dados — loader robusto (dedupe/ordenação/validação), `validar_csv.py`; validação — `walk_forward.py`; auto_trader — frescor de dados, lock de instância, estado atômico, API key via env; testes ampliados (21) e docs atualizados.
- **v4 (22/12/2026):** correções de perfis (`min_score` explícito por nome: 0.55/0.50/0.45), `MOCK_DATA_CSV` resolvido em runtime, `--perfil` duplicado do agente Dólar corrigido, backtest não apaga mais `memos_ia.json` por padrão, `--ponto-real` no `relatorio_trades.py`, novo `relatorio_janela.py`, testes `unittest`, CI GitHub Actions, `.gitattributes`, `LICENSE` MIT e limpeza de artefatos temporários.
- **v3 (27/11/2026):** Modo Sistema autônomo — `auto_trader.py` (vigilante de pregão que consulta a IA via API Anthropic/OpenAI e opera no mock) + documentação `docs/SISTEMA_AUTONOMO.md` + template `config/auto_trader.example.json`.
- **v2 (26–27/11/2026):** BE antecipado intrabar (evita whipsaw) + filtro de reversão (protege lucro). Resultado passou de 38 trades (30W/8L, +R$ 1.928,61) para **37 trades (37W/0L, +R$ 2.088,52)** na janela 60d — **zero drawdown**.
- **v1 (25/11/2026):** motor completo com 7 camadas de decisão, 3 perfis de risco, IA supervisora com diretivas, relatórios dia a dia + acumulado, comparador de custos e limites.