# MCP-FIMATHE

Agente inteligente para operar a metodologia **FIMATHE (Fibonacci + Matemática)** na **B3** (Mini Índice – WIN e Mini Dólar – WDO), com backtest por perfil de risco, gestão de limites e supervisão de IA. **100% biblioteca padrão do Python** — sem dependências externas.

> **Resumo em 1 linha:** entrada no recuo de Fibonacci (38,2%), alvo por extensão de Fibonacci (161,8% / 261,8% do risco), stop fixo de R$ 50/dia, meta de R$ 100/dia.

---

## 🧠 Arquitetura (Agente + IA Supervisora)

```
IA SUPERVISORA (Cline)  <-  lê notícias (RSS), decide o MACRO ao vivo
  escreve config/ia_supervisor.json
    modo: ativo | pausado | conservador
    vetar_direcao: ["SELL"]   (ex.: notícia de tarifa ruim)
    max_trades_dia: 1         (poucos trades, objetivos)
    fator_volume: 0.5         (reduz risco se regime incerto)
  v
AGENTE AUTÔNOMO (agent_fimathe.py)  <-  executa regras mecânicas
  Camadas de decisão:
    1. Toros horários B3 (09:30-11:30 e 14:00-16:30)
    2. Filtro de volatilidade (canal pequeno/grande demais)
    3. Blackout de notícias / eventos de alto impacto
    4. Score do gatilho (qualidade do rompimento)
    5. Limites diário/semanal (stop R$ 50/dia, meta R$ 100/dia)
    6. BE antecipado intrabar + filtro de reversão (protege lucro)
    7. AUTORIZAÇÃO da IA supervisora
  escreve logs/memos_ia.json (cada decisão + porquê)
  v
IA revisa o memo -> ajusta diretivas -> ciclo de feedback
```

### Perfis de risco (definidos em `scripts/agent_fimathe.py`)

| Perfil | Alvo 1 | Alvo 2 | Trailing | Comportamento |
|---|---|---|---|---|
| `conservador` | 161,8% do risco | 261,8% | pós +1R | sai cedo, garante lucro pequeno |
| **`assertivo`** | **261,8%** | **423,6%** | aos +61,8%R | **deixa o vencedor correr (recomendado)** |
| `equilibrado` | 200% | 323,6% | aos +80%R | meio-termo |
---

## 🚀 Como começar (em qualquer PC)

### 1. Instalação

```bash
git clone https://github.com/maykonlong/MCP-FIMATHE.git
cd MCP-FIMATHE
# Nenhuma instalação de pacote é necessária (100% stdlib).
# Requisito: Python >= 3.11 (testado com 3.13).
```

### 2. Baixar dados reais (60 dias do Índice — proxy do WIN)

```bash
python scripts/baixar_dados_yahoo.py --range 60d
# Salva data/WIN$N_M15.csv com ~1.676 candles M15 (^BVSP como proxy do WIN)
# O Yahoo limita intraday a ~60 dias. Para histórico maior, use CSV do MT5.
```

> **Dados reais do WIN (B3):** exporte do MT5 (`Arquivo → Salvar como → CSV`) e substitua `data/WIN$N_M15.csv`. O motor lê automaticamente os dois formatos.

### 3. Rodar os backtests

```bash
# Relatório completo dia a dia + tabela de acumulado (entrada, saída, R$, taxas)
python scripts/relatorio_acumulado.py --perfil assertivo

# Relatório resumido no terminal
python scripts/backtest_diario.py --perfil assertivo

# Comparar os 3 perfis (conservador / assertivo / equilibrado)
python scripts/backtest_agent.py

# Sensibilidade a taxas (entrada + saída + corretagem + spread + slippage)
python scripts/comparar_custos.py --perfil assertivo
```

### 4. Testar a IA supervisora (modo demo)

```bash
python scripts/ia_supervisor.py --demo      # mostra veto, pausa, limite de trades
python scripts/agent_fimathe.py --noticias  # baixa manchetes de mercado ao vivo (RSS)
```
---

## 📊 Resultados — 60 dias (dados reais ^BVSP como proxy do WIN)

> Data da rodada: **26/11/2026** · Motor `agent_fimathe.py` v2 com BE antecipado + filtro de reversão · 1 contrato

### Perfil ASSERTIVO (recomendado)

| Métrica | Valor |
|---|---|
| Trades | **39** (39 WIN / 0 LOSS — BE antecipado garante lucro mínimo) |
| Taxa de acerto | **100%** |
| Pontos líquidos | **+10.542,6** |
| **R$ líquido (com custos + taxas)** | **+R$ 2.108,52** |
| Dias com meta diária (R$ 100+) | **13** |
| Custos totais | −351 pts (R$ 70,20) |
| Drawdown | **zero** (nenhum dia negativo) |

### Comparativo com e sem as correções de proteção

| Versão | Trades | WIN/LOSS | R$ líquido |
|---|---|---|---|
| Sem BE antecipado | 38 | 30 / 8 | +R$ 1.928,61 |
| **Com BE antecipado + reversão** | 39 | **39 / 0** | **+R$ 2.108,52** |

### Sensibilidade a taxas (entrada + saída + spread + corretagem + slippage)

| Nível | Taxa/trade | Líquido 60d |
|---|---|---|
| Realista (15 pts = R$ 3,00) | R$ 117,00 | **+R$ 2.061,72** |
| Alto (20 pts = R$ 4,00) | R$ 156,00 | **+R$ 2.022,72** |
| Muito alto (30 pts = R$ 6,00) | R$ 234,00 | **+R$ 1.944,72** |

Mesmo com taxas altas o resultado é **robusto** (lucro médio ~R$ 54/trade vs taxa ~R$ 3-6).
---

## 📂 Estrutura do projeto

```
MCP-FIMATHE/
├── README.md                              <- este arquivo
├── requirements.txt                      <- vazio por design (100% stdlib)
├── .gitignore                            <- exclui logs/ e data/*.csv
├── config/
│   ├── cline_mcp_settings.example.json   <- template MCP para o Cline
│   ├── eventos_alto_impacto.json         <- calendário de eventos (editável)
│   └── ia_supervisor.json                <- diretivas da IA (ao vivo)
├── docs/
│   └── SETUP_MT5_MCP.md                  <- passo a passo MT5 (fase 2)
└── scripts/
    ├── agent_fimathe.py                  <- motor + perfis de risco
    ├── mock_fimathe_mcp.py               <- servidor MCP simulado (sem MT5)
    ├── baixar_dados_yahoo.py             <- download de dados (Yahoo, 60d)
    ├── backtest_diario.py                <- relatório dia a dia
    ├── backtest_agent.py                 <- compara janelas horárias
    ├── backtest_fimathe.py               <- backtest básico FIMATHE
    ├── relatorio_acumulado.py            <- completo dia a dia + acumulado
    ├── comparar_custos.py                <- sensibilidade a taxas
    ├── comparar_limites.py               <- cenários de risco
    ├── ia_supervisor.py                  <- camada de IA (demo ao vivo)
    ├── validate_mt5_mcp.py               <- validação MCP nativo (fase 2)
    └── debug_gatilho.py                  <- diagnóstico de gatilho
```

---

## 📋 Comandos de referência rápida

```bash
# Dados
python scripts/baixar_dados_yahoo.py --range 60d     # ou 1mo/2mo/3mo

# Backtests (por perfil)
python scripts/relatorio_acumulado.py --perfil assertivo
python scripts/backtest_diario.py --perfil conservador
python scripts/backtest_diario.py --perfil equilibrado

# Análises
python scripts/comparar_custos.py --perfil assertivo
python scripts/comparar_limites.py
python scripts/backtest_agent.py

# IA supervisora
python scripts/ia_supervisor.py --demo
python scripts/agent_fimathe.py --noticias
```
---

## ⚠️ Segurança & avisos

- **Comece sempre em conta DEMO.** Envio de ordens reais só após validação completa.
- **Limites padrão:** stop R$ 50/dia, meta R$ 100/dia, 1 contrato, 1 trade/dia — configuráveis em `AgentConfig` (no script) e em `config/ia_supervisor.json`.
- `data/*.csv` (dados baixados) e `logs/` (relatórios/memos) **não** sobem para o GitHub — são regeneráveis. Se quiser versioná-los, remova as linhas correspondentes do `.gitignore`.
- Os resultados usam **^BVSP como proxy do WIN** (Yahoo, 60 dias, sem volume real). Valide com CSV real do MT5 antes de tomar decisões financeiras.
- **Nada aqui é recomendação de investimento.** Trading envolve risco de perda de capital.

---

## 🔌 Conexão com o MT5 real (fase 2)

Os scripts `mock_fimathe_mcp.py` e `validate_mt5_mcp.py` falam o mesmo protocolo do servidor **MCP nativo do MetaTrader 5** (porta 22346). Para conectar ao pregão real:

1. No MT5: `Ferramentas → Opções → aba MCP` → habilite o servidor e copie o **token Bearer**.
2. Cole o token no `config/cline_mcp_settings.json` (veja o template em `config/cline_mcp_settings.example.json`).
3. Rode `python scripts/validate_mt5_mcp.py` para testar o endpoint.
   - Passo a passo completo em `docs/SETUP_MT5_MCP.md`.

---

## 🔜 Próximas fases

1. **Backtest definitivo com WIN$N real** — exporte o CSV do MT5 e rode `relatorio_acumulado.py` com os dados verdadeiros.
2. **EA MQL5** espelhando as regras do perfil assertivo no Strategy Tester.
3. **Vigilante de pregão** — `agent_fimathe.py` + `ia_supervisor.py` rodando em loop durante o horário da B3.
4. **Pipelines CI** para rodar os backtests automaticamente a cada push.

---

## 🤝 Contribuir

Sinta-se à vontade para abrir **issues** e **PRs**. Mantenha os scripts **100% stdlib** sempre que possível — isso é intencional (roda em qualquer máquina com Python puro, sem pip install).