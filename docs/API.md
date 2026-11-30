# API

A API é FastAPI. Pelo nginx, ela fica em `https://<seu-endereço>/`.

**Documentação interativa completa (com o formato exato de cada corpo de requisição):**
- **Como abrir:** suba em modo desenvolvimento e acesse http://localhost:8000/docs.

  ```bash
  docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
  ```

- **Em produção:** o `/docs` fica bloqueado.

## Autenticação

Todas as rotas de dados exigem o cabeçalho `Authorization: Bearer <access_token>`.

### Entrar

```bash
curl -k -X POST https://localhost/auth/token \
  -d "username=SEU_USUARIO" --data-urlencode "password=SUA_SENHA"
```

Resposta:

```json
{ "access_token": "…", "refresh_token": "…", "token_type": "bearer" }
```

### Validade dos tokens

- **Access token:** 30 minutos (`JWT_EXPIRE_MINUTES`).
- **Refresh token:** 7 dias.

### Renovar

```bash
curl -k -X POST https://localhost/auth/refresh \
  -H "Content-Type: application/json" -d '{"refresh_token":"…"}'
```

### Respostas de erro do login

| Código | Quando |
|--------|--------|
| 401 | Token inválido, expirado, de usuário apagado ou desativado, ou emitido antes da última troca de senha |
| 503 | Banco fora do ar (só o `ADMIN_USER` do `.env` entra) |
| 429 | Limite de requisições do nginx atingido |

## Rotas públicas

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/health` | `{"status":"ok"}` se o backend está no ar |
| GET | `/` | `{"status":"online"}` |
| POST | `/auth/token` | Login (formulário `username`, `password`) |
| POST | `/auth/refresh` | Novo par de tokens a partir do refresh token |
| GET | `/api/v1/legal/info` | Dados do operador e versões dos termos (para a tela de login) |

## Relatórios e mercados

Prefixo `/api/v1`, com login.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/dashboard` | Relatório completo mais recente (cache Redis, ou o último do banco) |
| GET | `/status` | Hora em Brasília, próximo disparo e se já há relatório de hoje |
| GET | `/history?days=30` | Um item por dia: data, `pipeline_id`, sentimento, confiança, `origem` (`real` ou `simulado`) e `reserva`. `days` de 1 a 365 |
| GET | `/history/report/date/{AAAA-MM-DD}` | Relatório completo de um dia |
| GET | `/history/report/pipeline/{AAAAMMDD_HHMMSS}` | Relatório completo de uma execução |
| GET | `/news/{mercado}` | Notícias e resumo do mercado no relatório atual |
| GET | `/screener/{mercado}` | Screener técnico do mercado (6 bolsas principais) |
| GET | `/best-tips` | Melhores ativos por mercado |
| GET | `/best-tips/history?days=30` | Histórico dos Melhores ativos |
| GET | `/backtest?days=30&min_score=85` | Como as recomendações passadas se saíram até hoje |

**Mercados válidos:** `brasil`, `eua`, `alemanha`, `inglaterra`, `japao`, `turquia`, `franca`, `hongkong`, `india`, `canada`, `coreia`, `australia`.

## IAs

Prefixo `/api/v1`, com login.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/ai-responses/{pipeline_id}` | Resposta de cada IA numa execução |
| GET | `/ai-responses/provider/{provedor}?days=30` | Histórico de uma IA |
| GET | `/ai-performance?days=30` | Sucesso, custo e confiança média por IA |
| GET | `/ai-providers/presets` | Provedores que o usuário pode conectar |
| GET | `/ai-providers` | IAs cadastradas (a chave aparece só com os 4 últimos caracteres) |
| POST | `/ai-providers` | Cadastra uma IA (`provider`, `model`, `api_key` e `name` opcional) |
| POST | `/ai-providers/{id}/test` | Testa a chave |
| POST | `/ai-providers/{id}/toggle` | Liga ou desliga (`{"enabled": true}`) |
| POST | `/ai-providers/{id}/delete` | Remove |

## Carteiras

Prefixo `/api/v1/carteiras`, com login. Cada pessoa vê só as próprias carteiras.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET / POST | `/carteiras` | Lista / cria carteira (real ou simulada) |
| GET / PATCH / DELETE | `/carteiras/{pid}` | Detalhe / edita / apaga |
| GET | `/carteiras/{pid}/resumo` | Valor, rentabilidade, drawdown e Sharpe contra o CDI |
| POST | `/carteiras/{pid}/duplicar` | Copia a carteira |
| POST, PATCH, DELETE | `/carteiras/{pid}/operacoes[/{tid}]` | Compras e vendas de ações |
| POST, DELETE | `/carteiras/{pid}/proventos[/{iid}]` | Dividendos e JCP |
| POST, DELETE | `/carteiras/{pid}/poupancas[/{aid}]` e `/movimentos` | Poupança e seus depósitos e saques |
| POST, DELETE | `/carteiras/{pid}/cdbs[/{cid}]` e `/resgates` | CDBs e resgates |
| POST, DELETE | `/carteiras/{pid}/fluxos[/{fid}]` | Aportes e retiradas de caixa |
| POST, DELETE | `/carteiras/{pid}/liquidacoes[/{sid}]` | Liquidação de frações após eventos |
| PUT | `/carteiras/{pid}/pesos` | Pesos da carteira simulada |
| POST | `/carteiras/{pid}/montecarlo` | Simulação de Monte Carlo |
| GET | `/carteiras/{pid}/auditoria` | Histórico de alterações |
| POST | `/carteiras/comparar` | Compara carteiras e índices na mesma base |
| GET | `/carteiras/series/{nome}` | Séries de referência (CDI, Selic, poupança) |
| GET, PATCH | `/carteiras/ativos[/{iid}]` | Ativos cadastrados |
| GET, POST, PATCH, DELETE | `/carteiras/eventos[/{eid}]` | Desdobramentos e grupamentos |
| POST | `/carteiras/ferramentas/preco-medio`, `/lote`, `/evento` | Calculadoras |

O nginx permite até 120 requisições por minuto em `/api/v1/carteiras`.

## Conta e LGPD

Prefixo `/api/v1`, com login.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/conta/termos` | Se o usuário já aceitou a versão vigente |
| POST | `/conta/termos` | Registra o aceite das versões vigentes (`{"termos": "…", "privacidade": "…"}`, como vêm de `/legal/info`) |
| GET | `/conta/meus-dados` | Exporta em JSON tudo o que está ligado à conta |
| POST | `/conta/meus-dados/excluir` | Apaga os dados da conta. Exige `{"confirmacao":"EXCLUIR MEUS DADOS"}` |

## Admin

Prefixo `/api/v1/admin`. Só o usuário `administrator`, exceto `/me`.

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/admin/me` | Diz se o usuário logado é admin (qualquer usuário logado) |
| GET / POST | `/admin/users` | Lista / cria usuários |
| PATCH | `/admin/users/{username}` | Ativa, desativa e marca como admin |
| PUT | `/admin/users/{username}/password` | Troca a senha (derruba as sessões abertas) |
| DELETE | `/admin/users/{username}` | Apaga. Recusa o admin do `.env` e os usuários do `AUTH_USERS` (desative-os) |
| GET | `/admin/portfolios` | Carteiras de todos os usuários |
| GET | `/admin/portfolios/{id}/comparacao` | Carteira contra o índice do país |
| POST | `/admin/portfolios/{id}/montecarlo` | Monte Carlo de qualquer carteira |
| POST | `/admin/chatbot` | Assistente de investimentos com regras de segurança |

## Só em desenvolvimento

| Método | Rota | Descrição |
|--------|------|-----------|
| POST | `/run-now` | Dispara a análise (com login; existe só com `ENVIRONMENT=development`) |

## Exemplo completo

```bash
TOKEN=$(curl -sk -X POST https://localhost/auth/token \
  -d "username=SEU_USUARIO" --data-urlencode "password=SUA_SENHA" | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

curl -sk https://localhost/api/v1/history?days=7 -H "Authorization: Bearer $TOKEN"
```
