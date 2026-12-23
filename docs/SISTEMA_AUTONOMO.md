# 🤖 Sistema Autônomo FIBORANGE (`auto_trader.py`)

O **vigilante de pregão** é a evolução do projeto para o modo **Sistema**: em vez
de um humano/IA operar manualmente, o `auto_trader.py` roda sozinho durante o
horário da B3, atualiza os candles, detecta o gatilho FIBORANGE, consulta uma IA
real (OpenRouter/Anthropic/OpenAI/DeepSeek/Gemini/Cohere) via API e executa no **mock (conta demo)** — tudo com
**100% stdlib** (sem pip).

> ⚠️ **Comece SEMPRE em conta DEMO (mock).** O envio de ordens reais (MT5) ainda
> é uma funcionalidade futura. Este guia cobre o modo mock, pronto para evoluir.

---

## 1. O que ele faz (fluxo do loop)

```
loop (a cada check_segundos, dentro da janela 09:30–16:30, dias úteis):
  1. atualiza dados  (Yahoo ao vivo OU CSV)
  2. gerencia posição aberta (stop / alvo / BE / trailing / protetor / fim de dia 17:00)
  3. checa circuit breakers (meta R$ 100 / stop R$ 50)
  4. detecta sinal no último candle fechado (canal + score + tendência + blackout)
  5. consulta a IA → diretivas (modo, veto, max_trades, fator_volume)
  6. respeita as diretivas → abre ou não a ordem no mock
  7. salva estado e dorme
```

O **estado** (PnL de hoje, nº de trades, último sinal) fica em
`logs/auto_trader_state.json`. Cada ação vira uma linha em `logs/auto_trader.log`
e um **memo** em `logs/memos_ia.json` (para a IA auditar).

---

## 2. Comandos

| Comando | O que faz |
|---|---|
| `python scripts/auto_trader.py --setup` | Assistente interativo que cria `config/auto_trader.json` (perfil, token, dados, risco, janela). |
| `python scripts/auto_trader.py --run` | Inicia o vigilante (loop). Para com **Ctrl+C** ou `--stop`. |
| `python scripts/auto_trader.py --status` | Mostra config, estado, PnL, diretivas da IA, posições e saldo do mock. |
| `python scripts/auto_trader.py --stop` | Cria `logs/.auto_trader_stop` — o vigilante encerra no próximo ciclo com segurança. |
| `python scripts/auto_trader.py --selftest` | Valida config/IA/dados sem operar (1 ciclo + chamada de teste à IA se houver token). |

---

## 3. Primeira configuração (`--setup`)

```bash
python scripts/auto_trader.py --setup
```

O assistente pergunta (aperte **Enter** para usar o padrão):

1. **Perfil de risco** — `conservador_55` | `moderado` | `equilibrado_50` (padrão) | `assertivo_45` | `agressivo` | `custom`.
2. **Modo de execução** — `mock` (demo). `mt5` é reservado para o futuro.
3. **Fonte de dados** — `csv` (usa `data/WIN$N_M15.csv`), `yahoo` (baixa ao vivo
   do Ibovespa `^BVSP`) ou `sintetico`.
4. **IA supervisora** — `openrouter` (padrão) | `opencode` | `anthropic` | `openai` | `deepseek` | `gemini` | `cohere` | `nenhum`. O `opencode` usa endpoint OpenAI-compatível definido em `ia.url` (obrigatório) e token em `ia.api_key` ou `OPENCODE_API_KEY`.
5. **Modelo** — ex.: `openrouter/auto` (OpenRouter, padrão), `openrouter/free` (gratuito) ou qualquer ID listado no `config.html` (botão "Carregar modelos da API").
6. **TOKEN da IA** — cole sua chave (veja como obter abaixo).
7. **Risco** — volume (contratos), stop diário (R$ 50) e meta diária (R$ 100).
8. **Loop** — checar a cada N segundos, início/fim do horário.

Ao final cria **`config/auto_trader.json`** — **contém seu TOKEN!** Ele está no
`.gitignore` e **NÃO deve ser commitado**. O template versionado (sem token) é
`config/auto_trader.example.json`.

**Recomendado (v5):** deixe `ia.api_key` vazio e use a variável de ambiente do
provedor (`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.).
O vigilante aceita a chave via env sem gravá-la em disco.

### Calendário de eventos / feriados
```bash
python scripts/atualizar_eventos.py --dias 30
python scripts/atualizar_eventos.py --de 2026-12-22 --ate 2027-03-31 --provedor regras
```
Sem chave, use `--provedor regras` (aproximado, marcado `"aprox"`). Com chave em
`TRADING_ECONOMICS_KEY`, `FINNHUB_KEY` ou `FMP_API_KEY`, o `--provedor auto` busca
eventos reais de Brasil/EUA com impacto alto. `--feriados` gera `config/feriados_b3.json`.

### Segurança operacional
- `seguranca.exigir_dados_frescos`: bloqueia trades se o último candle estiver mais
  velho que `max_idade_minutos` (padrão 60) em fontes ao vivo.
- `seguranca.lock_instancia`: evita duas instâncias simultâneas (`logs/.auto_trader.lock`).
- Estado salvo atomicamente; `--status` e `--selftest` mostram o frescor dos dados.

### Como obter o token
- **OpenRouter (padrão):** crie uma conta em https://openrouter.ai e gere uma chave em https://openrouter.ai/keys.
- **Claude/Anthropic:** crie uma conta em https://console.anthropic.com e
  gere uma chave de API em *API Keys*.
- **OpenAI/GPT:** crie uma conta em https://platform.openai.com, adicione crédito
  e gere uma chave em *API Keys*.

Sem token, o sistema continua funcionando usando as diretivas manuais de
`config/ia_supervisor.json` (você edita: `modo`, `vetar_direcao`, `max_trades_dia`,
`fator_volume`).

---

## 4. Dados (`fonte_dados`)

- **`csv` (padrão):** lê `data/WIN$N_M15.csv`. Para produção, exporte o CSV do
  `WIN$N` no MetaTrader 5 (veja `docs/SETUP_MT5_MCP.md`) e substitua o arquivo.
- **`yahoo`:** a cada ciclo baixa os candles M15 do `proxy_symbol` (`^BVSP`)
  usando `baixar_dados_yahoo.py`. Sem internet, cai para CSV/sintético.
- **`sintetico`:** gera dados sintéticos determinísticos do mock.

> `data/` está no `.gitignore` — os CSVs são regeneráveis e não sobem ao GitHub.

---

## 5. Risco e limites (config)

| Campo | Padrão | Significado |
|---|---|---|
| `risco.volume` | 1 | contratos por trade |
| `risco.stop_diario_brl` | 50 | para o dia se perder R$ 50 |
| `risco.meta_diaria_brl` | 100 | para o dia se ganhar R$ 100 |
| `loop.check_segundos` | 60 | intervalo entre ciclos |
| `loop.horario_inicio/fim` | 09:30/16:30 | janela de operação |
| `loop.dias_semana` | 0–4 | seg–sex |

O vigilante respeita esses limites automaticamente (não abre novas entradas se a
meta/stop diário for atingido).

---

## 6. Monitoramento

### Log de eventos
```bash
python scripts/auto_trader.py --status
```
Mostra config, estado (PnL, trades), último sinal, diretivas da IA, posições
abertas e saldo da conta mock.

### Log contínuo
Tudo é gravado em `logs/auto_trader.log` e o estado em
`logs/auto_trader_state.json` (ambos gitignored).

### Memo da IA
```bash
python scripts/ia_supervisor.py --memo
```
Lista as decisões (entradas/saídas) registradas em `logs/memos_ia.json`, que a
IA auditada usa para ajustar as diretivas.

---

## 7. Perguntas frequentes

**Preciso instalar algo?** Não. É 100% biblioteca padrão do Python ≥ 3.11.

**Sem token, funciona?** Sim. Sem token o sistena usa as diretivas manuais de
`config/ia_supervisor.json` (sem chamada à IA).

**O vigiante opera no mercado real?** Não ainda. Roda no mock (demo). Espere a
fase de integração com o MT5 real.

**Como parar o vigilante com segurança?**
- Em outro terminal: `python scripts/auto_trader.py --stop`
- Ou pressione **Ctrl+C** no terminal do `--run`.

**Posso deixar rodando o pregão inteiro?** Sim, foi feito para isso. Ele dorme
fora da janela/dias e só opera dentro do horário configurado.

**Nunca subir o token:** `config/auto_trader.json` e `.env` estão no `.gitignore`.
Confira com `git status --short` antes de um push.