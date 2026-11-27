# Setup: MT5 Demo + MCP nativo + Cline

Guia passo a passo para configurar o fluxo completo.

## 1. Abrir conta demo B3 no MetaTrader 5

1. Escolha uma corretora com MT5 e acesso à B3 (XP, Rico, Clear, Toro etc.).
2. Crie a conta **Demo** no site da corretora e anote:
   - Servidor (ex.: `Clear-Demo`, `XPMT5-Demo`)
   - Login (número) e senha
3. Instale o MetaTrader 5: https://www.metatrader5.com/pt/download
4. No MT5: `Arquivo → Conectar à Conta de Negociação` → insira login/senha/servidor.

> **Alternativa 24/7:** conta demo da própria MetaQuotes (`MetaQuotes-Demo`) para testar
> o protocolo MCP fora do horário da B3 (09h00–18h25), usando pares 24h.

## 2. Habilitar os servidores MCP nativos no MT5

> Requer build recente do MT5 (suporte MCP nativo da MetaQuotes).

1. Abra `Ferramentas → Opções (Tools → Options)`.
2. Vá até a aba **MCP**.
3. Habilite os endpoints locais. O padrão é:
   - URL: `http://127.0.0.1:22346/mcp`
   - Autenticação: **Bearer token** (gerado pelo próprio terminal)
4. Clique em **Copiar (Copy)** — o terminal gera um bloco JSON/TOML pronto.
5. (Opcional) Aba **AI Assistant**: restringe permissões — bloqueie
   `trade_send_market_order` (ordens reais) e acesso à shell até validar o agente.

## 3. Validar a conexão (sem Cline)

Com o MT5 aberto e logado na conta demo:

```powershell
cd "C:\Users\MaykonSilva\OneDrive - C&M SOFTWARE LICENCIAMENTO DE SISTEMAS LTDA\Área de Trabalho\Arquivos Gerais\Automações\MCP-FIBORANGE"
python scripts\validate_mt5_mcp.py
```

O script aceita o token de 3 formas (na ordem):
1. Argumento: `python scripts\validate_mt5_mcp.py --token SEU_TOKEN`
2. Variável de ambiente: `MT5_MCP_TOKEN`
3. Pergunta interativa (sem eco no terminal)

Resultado esperado:
```
[OK] Endpoint respondeu ao initialize (session: ...)
[OK] 3+ tools listadas: terminal, metaeditor, marketdata...
```

## 4. Conectar o Cline ao MT5 via MCP

1. Copie `config/cline_mcp_settings.example.json` para o arquivo de configuração do Cline:
   - VS Code: `C:\Users\<Você>\AppData\Roaming\Code\User\globalStorage\saoudrizwan.claude-dev\settings\cline_mcp_settings.json`
   - Ou pelo painel do Cline: ícone MCP → `Configure MCP Servers` → `Edit Settings`.
2. Substitua `SEU_TOKEN_AQUI` pelo token Bearer copiado do MT5.
3. Reinicie/recarregue o Cline. O servidor `mt5-native` deve aparecer **connected**.
4. Teste pedindo ao agente: *"Use o servidor mt5-native para listar os tools disponíveis"*.

## 5. Teste de fumaça recomendado (na demo)

Peça ao agente, nesta ordem:

1. `consultar saldo e margem da conta` (leitura — seguro)
2. `consultar o tick atual de WIN$N` (leitura — seguro)
3. `abrir 1 minicontrato WIN de COMPRA e fechar imediatamente` (somente na **demo**)
4. `rodar um backtest rápido no Strategy Tester` (valida o endpoint terminal)

## 6. Próximos passos

- **Fase 2:** gerar o EA MQL5 FIBORANGE (CR, ZN, gatilho, BE nos 50%, parcial).
- **Fase 3:** agente supervisor — rotina de pré-abertura (08h45) lendo calendário
  econômico via `marketdata`, e auditoria pós-fechamento (18h00).
- **Fase 4:** backtest com dados contínuos (`WIN$N`, `WDO$N`) no Strategy Tester.

## Troubleshooting

| Problema | Causa provável | Solução |
|---|---|---|
| `Connection refused` na porta 22346 | MT5 fechado ou MCP desabilitado | Abrir o MT5 e habilitar na aba MCP |
| `401 Unauthorized` | Token errado/expirado | Recopiar o token na aba MCP do MT5 |
| Cline não conecta | Config em arquivo errado | Conferir caminho do `cline_mcp_settings.json` |
| Sem dados de WIN/WDO | Corretora demo sem B3 | Usar conta demo de corretora brasileira |
