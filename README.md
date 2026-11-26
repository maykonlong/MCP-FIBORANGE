# MCP-FIMATHE

Projeto para operar a metodologia **FIMATHE (Fibonacci + Matemática)** de Marcelo Ferreira na **B3** (Mini Índice – WIN e Mini Dólar – WDO), usando uma arquitetura híbrida:

```
┌─────────────────────┐       MCP (HTTP/JSON)        ┌──────────────────────┐
│   Agente IA         │ ◄──────────────────────────► │  MetaTrader 5        │
│   (Cline / Claude)  │   http://127.0.0.1:22346/mcp │  (servidores MCP     │
│                     │   Bearer token               │   nativos)           │
└─────────────────────┘                              └──────────┬───────────┘
         │                                                      │
         │  Decide QUANDO operar (regime, notícias, ATR)        │
         │                                                      ▼
         │                                           ┌──────────────────────┐
         └──────────────────────────────────────────►│  Conta Demo B3       │
                                                     │  (WIN / WDO)         │
                                                     └──────────────────────┘
```

## Fluxo completo

1. **MetaTrader 5 (Demo)** → terminal conectado a uma corretora com suporte a B3 (XP, Rico, Clear etc.).
2. **Servidores MCP nativos do MT5** → habilitados em `Ferramentas → Opções → aba MCP`. Expõem 3 endpoints:
   - `terminal` — saldo, margem, ordens (`trade_send_market_order`, `trade_modify_sl_tp`), gráficos, backtest.
   - `metaeditor` — criar/compilar código MQL5 via linguagem natural.
   - `marketdata` — notícias, calendário econômico, dados de mercado.
3. **Agente IA (Cline/Claude)** → conectado ao endpoint MCP do MT5, atuando como **supervisor**:
   - Antes do pregão (08h45): lê calendário econômico, define janelas de bloqueio de notícia.
   - Durante o pregão: valida se o canal FIMATHE está saudável (ATR, volume, VWAP) e autoriza o executor.
   - Após fechamento (18h00): audita os trades do dia e sugere ajustes.
4. **Executor (EA MQL5)** — camada rápida dentro do MT5: traça Canal de Referência (CR), Zona Neutra (ZN), dispara no fechamento do candle, aplica Break Even aos 50% e realização parcial.

## Estrutura do projeto

```
MCP-FIMATHE/
├── README.md                              ← este arquivo
├── docs/
│   └── SETUP_MT5_MCP.md                   ← passo a passo da configuração
├── config/
│   └── cline_mcp_settings.example.json    ← template para colar no Cline
├── scripts/
│   └── validate_mt5_mcp.py               ← teste de conexão MCP (sem Cline)
├── ea/                                    ← (futuro) Expert Advisor MQL5
└── data/                                  ← (futuro) CSVs históricos WIN$N / WDO$N
```

## Ordem recomendada de execução

1. ✅ Abrir conta demo e instalar/configurar o MT5 → ver `docs/SETUP_MT5_MCP.md`
2. ✅ Habilitar o servidor MCP nativo no MT5 e copiar o token Bearer
3. ✅ Rodar `python scripts/validate_mt5_mcp.py` para confirmar que o endpoint responde
4. ✅ Colar a config em `cline_mcp_settings.json` do Cline e testar ("liste os tools do MT5")
5. ⏭️ Gerar o EA MQL5 da estratégia FIMATHE (próxima fase)
6. ⏭️ Backtest no Strategy Tester com dados contínuos (`WIN$N`, `WDO$N`)

## ⚠️ Segurança

- **Comece sempre em conta DEMO.** O envio de ordens reais só depois de validação completa.
- Na aba **AI Assistant** do MT5, restrinja permissões: bloqueie envio de ordens reais até confiar no agente.
- Nunca compartilhe o token Bearer do endpoint MCP.
