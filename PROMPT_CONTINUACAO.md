# 📋 PROMPT DE CONTINUAÇÃO — Projeto MCP-FIBORANGE

> ⚠️ **DOCUMENTO HISTÓRICO (27/11/2026).** O checklist abaixo já foi executado e o
> estado atual do projeto está no `README.md` (defaults `equilibrado_50` + OpenRouter,
> `tradingview_csv.py`, testes/CI, correções de 22/12/2026). Use este arquivo apenas
> como referência de contexto; não siga os itens marcados como pendentes.
>
> Cole este documento inteiro na nova janela do agente (Cline/Claude/Codex)
> e peça: **"Execute o checklist abaixo até o fim, incluindo commit e push."**

---

## 1. IDENTIDADE DO PROJETO

- **Nome:** MCP-FIBORANGE (antes chamava MCP-FIMATHE — **renomeado para marca neutra**)
- **Repositório GitHub:** `https://github.com/maykonlong/MCP-FIBORANGE` (branch `main`)
- **Pasta local:** `C:\Users\MaykonSilva\OneDrive - C&M SOFTWARE LICENCIAMENTO DE SISTEMAS LTDA\Área de Trabalho\Arquivos Gerais\Automações\MCP-FIBORANGE`
- **Linguagem:** Python ≥ 3.11 — **100% biblioteca padrão (stdlib). PROIBIDO usar pip/pandas/numpy/fastmcp/pydantic** (política de Controle de Aplicativo desta máquina bloqueia DLLs compiladas).
- **Estratégia:** FIBORANGE = Fibonacci + Range aplicado ao Mini Índice B3 (WIN), candles M15, intraday.
- **Arquitetura "cérebro duplo":** agente mecânico (regras puras) + IA supervisora (macro).

---

## 2. O QUE JÁ ESTÁ FEITO (NÃO REFAZER)

### 2.1 Renomeação FIMATHE → FIBORANGE (concluída)
- Repositório GitHub renomeado: `maykonlong/MCP-FIBORANGE` ✅
- Remote git local aponta para `https://github.com/maykonlong/MCP-FIBORANGE.git` ✅
- Pasta local renomeada para `MCP-FIBORANGE` ✅
- Scripts renomeados com `git mv` (histórico preservado):
  - `agent_fimathe.py` → `agent_fiborange.py`
  - `mock_fimathe_mcp.py` → `mock_fiborange_mcp.py`
  - `backtest_fimathe.py` → `backtest_fiborange.py`
- Conteúdo de 15 arquivos substituído: zero ocorrências de "FIMATHE" ✅
- Commit `23c19b2` publicado. Histórico antigo AINDA contém "FIMATHE" em mensagens — decidir com o usuário se quer reescrever histórico (não fazer sem pedir).

### 2.2 Motor e scripts existentes (funcionando)
| Arquivo | Função |
|---|---|
| `scripts/agent_fiborange.py` | ⭐ Motor: 7 camadas de decisão, perfis, backtest, selftest |
| `scripts/mock_fiborange_mcp.py` | Servidor MCP mock (stdio/JSON-RPC) + dados sintéticos/CSV + conta demo |
| `scripts/ia_supervisor.py` | Camada de IA: diretivas (config/ia_supervisor.json) + memo (logs/memos_ia.json) |
| `scripts/baixar_dados_yahoo.py` | Baixa candles M15 do ^BVSP (Yahoo, stdlib) → `data/WIN$N_M15.csv` |
| `scripts/backtest_diario.py` | Relatório dia a dia |
| `scripts/relatorio_acumulado.py` | Relatório completo + acumulado |
| `scripts/backtest_agent.py` | Compara janelas horárias |
| `scripts/comparar_custos.py` | Sensibilidade a custos |
| `scripts/comparar_limites.py` | Cenários de risco |
| `scripts/validate_mt5_mcp.py` | Valida MCP real do MetaTrader 5 (porta 22346) |
| `scripts/debug_gatilho.py` | Diagnóstico de entradas |
| `scripts/auto_trader.py` | ✅ Sistema autônomo — recriado e funcionando (ver README/docs atuais) |

### 2.3 Pastas e configurações existentes
```
MCP-FIBORANGE/
├── README.md                    # doc principal (já renomeado para FIBORANGE)
├── LICENSE                      # MIT (sem requirements.txt: 100% stdlib)
├── .gitignore                   # ignora logs/, data/*.csv, .env, *.log
├── config/
│   ├── cline_mcp_settings.example.json   # template MCP para o Cline
│   ├── eventos_alto_impacto.json         # calendário de eventos (editar com reais)
│   └── ia_supervisor.json                # diretivas da IA (auto_trader atualiza este arquivo)
├── docs/
│   └── SETUP_MT5_MCP.md         # passo a passo MT5 real via MCP
├── data/                        # (gitignored) WIN$N_M15.csv
├── logs/                        # (gitignored) relatórios + memos_ia.json
└── scripts/                     # todos os .py acima
```
---

## 3. OBSERVAÇÃO IMPORTANTE SOBRE ESTA MÁQUINA

- O PowerShell está em **ConstrainedLanguage mode** — comandos arbitrários .NET são bloqueados.
- Use **Python** para edições complexas de arquivos (já feito antes com script temporário).
- O VS Code desta máquina estava aberto na pasta antiga `MCP-FIMATHE` (inexistente), derrubando o terminal integrado. **Para o terminal funcionar, abrir o VS Code na pasta `MCP-FIBORANGE`**.
- CamelCase/acentos do caminho `OneDrive - C&M SOFTWARE...` são OK entre aspas.

---

## 4. TAREFA PRINCIPAL — RECRIAR `scripts/auto_trader.py` (SISTEMA AUTÔNOMO)

### 4.1 O que o usuário quer
Um programa que ele **inicia, configura (perfil, token da IA, dados, conta) e deixa operando sozinho** durante o pregão B3, consultando uma IA via API (Anthropic ou OpenAI) para decidir o macro. Deve funcionar em conta DEMO (mock, sem MT5) e ser preparado para MT5 real no futuro.

### 4.2 Especificação (seguir exatamente)
**Comandos CLI:**
- `python auto_trader.py --setup` → assistente interativo que grava `config/auto_trader.json`
- `python auto_trader.py --run` → loop vigilante de pregão
- `python auto_trader.py --status` → mostra estado atual
- `python auto_trader.py --stop` → cria flag de parada segura
- `python auto_trader.py --selftest` → valida config/IA/dados sem operar

**Estrutura de `config/auto_trader.json` (criada pelo --setup):**
```json
{
  "perfil": "assertivo",
  "modo_execucao": "mock",
  "fonte_dados": "csv",
  "csv_path": "data/WIN$N_M15.csv",
  "symbol": "WIN$N",
  "proxy_symbol": "^BVSP",
  "ia": {
    "provedor": "anthropic",
    "modelo": "claude-sonnet-4-20250514",
    "api_key": "",
    "max_tokens": 300,
    "temperatura": 0.2
  },
  "loop": {
    "check_segundos": 60,
    "horario_inicio": "09:30",
    "horario_fim": "16:30",
    "dias_semana": [0, 1, 2, 3, 4]
  },
  "risco": {
    "volume": 1,
    "stop_diario_brl": 50.0,
    "meta_diaria_brl": 100.0
  }
}
```
**Funções obrigatórias no script:**
1. `carregar_config()` / `salvar_config()` — merge com `CONFIG_PADRAO` (nunca faltar chave)
2. `carregar_estado()` / `salvar_estado()` — `logs/auto_trader_state.json`
3. `log()` — imprime e anexa em `logs/auto_trader.log`
4. `configurar()` — wizard com `input()`; validar perfil/provedor; **guardar token apenas em `config/auto_trader.json` (NÃO commitar — garantir que .gitignore tenha `config/auto_trader.json` ou instrução de não subir token)**
5. `consultar_ia(cfg, contexto)` — POST via `urllib` para Anthropic (`api.anthropic.com/v1/messages`, header `x-api-key` + `anthropic-version: 2023-06-01`) ou OpenAI (`api.openai.com/v1/chat/completions`, header `Authorization: Bearer`); prompt pede **APENAS JSON** com `{modo, vetar_direcao, max_trades_dia, fator_volume, observacoes}`; salva resultado também em `config/ia_supervisor.json` para o motor ler;
6. `atualizar_dados(cfg)` — se `yahoo`: chamar `baixar()` do `baixar_dados_yahoo`; depois `_load_or_generate()` do mock
7. `detectar_sinal(cfg, candles)` — reproduzir camadas do motor de `agent_fiborange.run_agent_backtest` para o **último candle fechado**: sessão B3 (`hora_ok`), volatilidade (canal `[atr_min, atr_max]`), blackout (`em_blackout`), rompimento+`score_gatilho >= min_score`, tendência do dia; retornar dicionário com `{gatilho, lado, preco, canal, score, R, stop, alvo1}` e R capado por `stop_diario`
8. `abrir_posicao(cfg, sinal, diretivas)` — `_t_send_order` (mock) com `side/volume/sl/tp`; volume multiplicado por `fator_volume` da IA; `memo("entrada", ...)`
9. `gerenciar_posicao(cfg, candles, diretivas, estado)` — via `_t_get_positions`/`_t_close_position`: checar stop, alvo1, fim de sessão (`>= FECHO_SESSAO` "17:00"); atualizar `estado["pnl_hoje_pts"]`, `estado["trades_hoje"]`; `memo("saida", ...)`
10. `run_vigilante()` — loop `while not STOP_FLAG.exists()`; filtrar `dias_semana` e janela `horario_inicio..horario_fim`; a cada `check_segundos`: atualiza dados → detecta sinal → consulta IA → respeita diretivas (pausado/veto/max_trades) → abre → gerencia posição → salva estado → `time.sleep`; `KeyboardInterrupt` encerra com segurança
11. `status()` — imprime config, estado, posições abertas e saldo do mock
12. `para()` — cria `logs/.auto_trader_stop`
13. `selftest()` — importa módulos, carrega dados, chama `detectar_sinal`, e se houver API key, faz 1 chamada de teste e imprime a resposta

**Requisitos técnicos do script:**
- `from __future__ import annotations`
- `sys.path.insert(0, str(Path(__file__).resolve().parent))` — importa os módulos irmãos
- Importar: `mock_fiborange_mcp` (STATE, _load_or_generate, _t_send_order, _t_close_position, _t_get_positions, _t_get_account_info, TICK_VALUE), `agent_fiborange` (perfil, hora_ok, load_eventos, em_blackout, score_gatilho, FECHO_SESSAO), `ia_supervisor` (DIRETIVAS_PADRAO, carregar_diretivas, memo, limpar_memo)
- `main()`: `for stream in (sys.stdout, sys.stderr): stream.reconfigure(encoding="utf-8", errors="replace")`
- **NÃO usar acentos fora de string literals problemáticos** — arquivo em UTF-8 é OK (mock já usa).
- Ao editar arquivos grandes com a ferramenta de edição: **dividir em partes < 6000 caracteres** e **inserir SEMPRE no final do arquivo** (verificar último número de linha antes de inserir), para não corromper funções.

### 4.3 (RESOLVIDO) `auto_trader.py` foi recriado e está funcional
O estado atual inclui múltiplos símbolos (WIN/BRL=X), risco isolado/combinado,
OpenRouter e `config.html`. Consulte o README e `docs/SISTEMA_AUTONOMO.md`
(esta seção descreve apenas o problema histórico que originou o prompt).
---

## 5. TAREFAS ADICIONAIS (documentação completa)

1. **Atualizar `README.md`** — adicionar seção "🤖 Modo Autônomo (auto_trader.py)" com:
   - o que é, como usar `--setup` / `--run` / `--status` / `--stop` / `--selftest`
   - como obter token: https://console.anthropic.com (Claude) ou https://platform.openai.com (GPT)
   - fluxo do loop vigilante
   - diferença entre os 2 modos:
     - **Modo MCP:** Cline/cliente conecta no `mock_fiborange_mcp.py` via stdio (config `cline_mcp_settings.example.json`)
     - **Modo Sistema:** `auto_trader.py --run` roda sozinho (loop + IA via API)
2. **Criar `docs/SISTEMA_AUTONOMO.md`** — guia super detalhado do sistema autônomo (setup, token, dados, risco, como monitorar logs/memos, perguntas frequentes)
3. **Atualizar estrutura de pastas no README** para incluir `auto_trader.py`
4. **Criar `config/auto_trader.example.json`** (sem token) para versionar o template
5. **Checar `.gitignore`** — adicionar `config/auto_trader.json` (contém token!) mantendo `config/auto_trader.example.json` versionado
6. **Verificar que `data/` e `logs/` continuam gitignored**

---

## 6. VALIDAÇÃO (RODAR ANTES DO PUSH)

```bash
cd "C:\Users\...\MCP-FIBORANGE"
python -m py_compile scripts/auto_trader.py scripts/agent_fiborange.py scripts/mock_fiborange_mcp.py scripts/ia_supervisor.py
python scripts/auto_trader.py --selftest
python scripts/agent_fiborange.py --selftest
git status --short      # nada de data/, logs/, tokens
```

---

## 7. COMMIT E PUSH

```bash
git add README.md docs/ config/auto_trader.example.json .gitignore scripts/auto_trader.py
git commit -m "feat: sistema autonomo auto_trader.py + documentacao completa (modo MCP e modo sistema)"
git push origin main
```

**NUNCA commitar:** `config/auto_trader.json` (token), `config/ia_supervisor.json` (pode conter observações da IA, mas não token), `data/*.csv`, `logs/`.

---

## 8. ESTADO DESEJADO FINAL (definição de pronto)

- `python scripts/auto_trader.py --setup` cria config completa
- `python scripts/auto_trader.py --selftest` passa sem erros (com ou sem API key)
- `python scripts/auto_trader.py --status` mostra estado
- `--run` executa 1 ciclo de verificação sem crash (pode ser encerrado com Ctrl+C)
- README + docs/SISTEMA_AUTONOMO.md cobrem TODOS os pontos (MCP e sistema)
- Repositório GitHub atualizado com tudo (push ok)
- O usuário consegue clonar/abrir o projeto em OUTRO PC e seguir o guia do zero

---

## ✍️ SOLICITAÇÃO FINAL PARA O AGENTE NA NOVA JANELA

> "Execute o checklist do PROMPT_CONTINUACAO.md até o fim: recrie o
> `scripts/auto_trader.py` (sistema autônomo) conforme a seção 4, crie a
> documentação completa (seção 5), valide com testes (seção 6) e faça
> commit + push para o GitHub (seção 7). Ao terminar, me explique como
> usar os dois modos: MCP e Sistema Autônomo."