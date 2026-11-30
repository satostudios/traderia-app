# Arquitetura

## Visão geral

```mermaid
flowchart TB
    subgraph Internet
        U[Navegador]
        CF[Cloudflare Tunnel<br/>opcional]
    end
    subgraph Docker["Rede Docker traderia_network"]
        N[nginx<br/>React compilado + proxy HTTPS]
        B[backend<br/>FastAPI + APScheduler]
        P[(PostgreSQL 16)]
        R[(Redis 7)]
        L[LiteLLM<br/>gateway]
        O[Ollama<br/>IA local]
        C[cloudflared]
    end
    subgraph Externo["Serviços externos"]
        Y[yfinance]
        BC[Banco Central SGS]
        RSS[Feeds RSS de notícias]
        IA[IAs na nuvem]
    end
    U -->|443| N
    CF --> C --> N
    N -->|/api /auth /health| B
    B --> P
    B --> R
    B --> L --> O
    L --> IA
    B --> Y
    B --> BC
    B --> RSS
```

Só o **nginx** recebe conexões de fora (portas 80 e 443). Todo o resto conversa pela rede interna do Docker.

## Componentes

### Frontend (`frontend/`)
- **React 19 + Vite.** Os dados vêm da API com TanStack Query e as animações usam Framer Motion.
- **Gráficos:** SVG próprio em `components/charts/` (velas, linha, médias, volume, MACD e "Análise do período").
- **Telas principais:**
  - `Dashboard.jsx`: painel e consenso;
  - `MarketsView.jsx`: aba Mercados;
  - `HistoryModal.jsx`: histórico;
  - `carteiras/`: carteiras;
  - `AdminView.jsx`: painel admin;
  - `legal/`: termos, aceite e "Meus dados".
- **Login:** o token JWT fica no `localStorage` (`traderia_token`). Quando ele expira (30 minutos, por padrão) ou é recusado, o cliente HTTP (`api/client.js`) apaga o token e a tela volta ao login.
- **Produção:** `npm run build` gera arquivos estáticos que o nginx serve (multi-stage em `frontend/Dockerfile`).

### Backend (`backend/`)

| Pasta | Responsabilidade |
|-------|------------------|
| `main.py` | Cria o app FastAPI, registra rotas e, ao subir, cria tabelas, usuários extras, banco reserva e agendador |
| `api/` | Rotas HTTP (`routes.py`, `portfolio_routes.py`, `admin_routes.py`, `legal_routes.py`) e login (`auth.py`) |
| `pipeline.py` | Fluxo completo da análise diária |
| `scheduler.py` | Tarefas agendadas (APScheduler, fuso de Brasília) |
| `collectors/` | Cotações (`market_collector`), notícias (`news_collector`), `screener` e `best_tips` |
| `analytics/` | Volatilidade, risco e backtest |
| `ai_engine/` | Um cliente por provedor de IA, `orchestrator` (chama todas) e `aggregator` (consenso) |
| `portfolio/` | Motor das carteiras: aritmética `Decimal`, CDI, poupança, CDB, retorno ponderado pelo tempo e Monte Carlo |
| `legal/` | LGPD: versões dos termos, aceite, exportação e exclusão de dados |
| `admin/` | Usuários, visão das carteiras e assistente de IA com regras de segurança (`guardrails.py`) |
| `reserve/` | Carrega o banco reserva de `data/reserva/` |
| `db/` | Conexões assíncronas com PostgreSQL (`postgres.py`) e Redis (`redis_client.py`) |
| `models/` | Tabelas SQLAlchemy |
| `scripts/` | Tarefas de linha de comando (veja abaixo) |
| `tests/` | Testes pytest |

### MLOPS (`MLOPS/`)
Registra o custo e o uso de cada chamada de IA. A aba **Custos** mostra esses números.

### Gateway de IAs (`litellm/config.yaml`)
O LiteLLM expõe uma API única para todos os provedores, com fallbacks e tempos-limite. O backend fala com ele em `http://litellm:4000`. O Ollama (serviço `opencode`) serve a IA local em `http://opencode:11434`.

## Fluxo da análise diária

```mermaid
sequenceDiagram
    participant S as Agendador (10h19 seg–sex)
    participant P as pipeline.py
    participant M as Coletores
    participant A as Orquestrador de IAs
    participant D as PostgreSQL
    participant C as Redis
    S->>P: dispara
    P->>M: índices das 12 bolsas (yfinance)
    P->>M: notícias por país (RSS)
    P->>P: volatilidade e risco
    P->>M: Screener de todas as ações da lista (6 bolsas principais): 5 mais fortes com IA local + APIs, demais só APIs
    P->>M: Melhores ativos (6 bolsas principais)
    P->>A: rodada 1: análise dos 6 mercados principais
    P->>A: rodada 2: análise dos 6 mercados extras
    A-->>P: respostas + consenso (sentimento e confiança)
    P->>D: grava o relatório, as respostas e os Melhores ativos
    P->>C: guarda o relatório do dia em cache
```

**Por que duas rodadas:** o prompt com os 12 mercados de uma vez fica grande demais para a IA local (`qwen2.5:3b`, em CPU). Cada rodada leva um prompt do mesmo tamanho, e as respostas são juntadas no mesmo consenso.

**Quais IAs são chamadas:**
- **Gateway (LiteLLM):** só os modelos com chave no `.env`. Sem chave, a chamada só daria erro, então não entra.
- **Minhas IAs:** as IAs que os usuários cadastram entram na análise principal, no Screener, nos Melhores ativos e nas notícias.
- **IA local (Ollama):** entra em todas as etapas, menos na análise dos ativos de fora dos 5 mais fortes do Screener, porque ela é lenta em CPU.

**Garantias do pipeline:**
- **Uma execução por vez:** uma trava (`PIPELINE_LOCK`) impede duas análises simultâneas.
- **Consenso mesmo com falhas:** se uma IA falha, o consenso usa as que responderam. Se todas falham, o backend gera um consenso sintético a partir dos dados de mercado (`is_synthetic`).
- **Leitura do relatório:** `/api/v1/dashboard` lê primeiro o Redis e, se não achar, o relatório mais recente do PostgreSQL.

## Tarefas agendadas

| Tarefa | Quando | O que faz |
|--------|--------|-----------|
| `daily_market_analysis` | seg–sex, 10h19 (Brasília) | Roda o pipeline completo |
| `lgpd_purge_audit` | todo dia, 3h30 | Apaga o histórico de alterações das carteiras mais antigo que `AUDIT_RETENTION_DAYS` |

## Banco reserva

O arquivo `backend/data/reserva/traderia_reserva_v1.jsonl.xz` traz cerca de 11 meses de relatórios diários, respostas das IAs e Melhores ativos.

**Ao subir (`reserve/service.py`):**
- **Carga:** o backend carrega a reserva em segundo plano, **só acrescentando o que falta**.
- **Análise local vale mais:** se o servidor já tem análise própria de um dia, o dia da reserva não entra.
- **Sem repetição:** a tabela `reserve_imports` registra o que entrou, para não carregar de novo e para permitir desfazer.

**Dias simulados:** parte dos dias é sintética. Eles levam a marca `mlops.synthetic_backfill`, e a tela mostra "Simulado".

**Linha de comando:**
```bash
docker compose exec backend python -m backend.scripts.reserve_seed --status
docker compose exec backend python -m backend.scripts.reserve_seed --rollback --yes   # remove só o que a reserva inseriu
```

Para desligar a carga automática, use `RESERVE_AUTOLOAD=false`.

## Scripts de linha de comando (`backend/scripts/`)

| Script | Uso |
|--------|-----|
| `run_pipeline` | Roda a análise diária agora |
| `reserve_seed` | Status, carga e remoção do banco reserva |
| `build_reserve_dataset` | Gera um arquivo de reserva novo a partir de um backup JSON |
| `db_json_backup` | Exporta e importa o banco inteiro em JSON (a importação **apaga** os dados atuais) |
| `backfill_synthetic_reports` | Gera dias simulados para períodos sem análise (há `--rollback`) |
| `fix_synthetic_volatility` | Completa índice de medo e risco de dias simulados antigos (`--apply` grava) |
| `migrate_ai_responses` | Ajuste pontual da tabela de respostas das IAs |

Todos rodam assim: `docker compose exec backend python -m backend.scripts.<nome> [opções]`. Os que aceitam opções mostram a ajuda com `--help`.

## Decisões técnicas

- **Dinheiro em `Decimal`:** as carteiras usam `Decimal` com 40 dígitos de precisão, nunca `float`.
- **Rentabilidade por TWR:** o retorno ponderado pelo tempo não distorce o resultado com aportes e retiradas.
- **Tabelas criadas ao subir:** `Base.metadata.create_all` cria tabelas novas. Não há ferramenta de migrations (veja [DATABASE.md](DATABASE.md)).
- **Login com falha fechada:**
  - um token só vale para usuário que existe e está ativo;
  - trocar a senha ou desativar alguém derruba as sessões abertas;
  - sem banco, só o `ADMIN_USER` entra.
- **Limites por IP no nginx:**
  - `/api`: 30 por minuto;
  - `/auth`: 5 por minuto;
  - `/api/v1/backtest`: 60 por minuto;
  - `/api/v1/carteiras`: 120 por minuto.
- **Privacidade:**
  - a fonte é servida pelo próprio site, então o IP de quem acessa não vai para terceiros;
  - cotações e notícias são buscadas pelo servidor, nunca pelo navegador.
