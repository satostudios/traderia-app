# Docker

Toda a TraderIA roda com Docker Compose. Este documento explica cada serviço e os comandos do dia a dia.

## Serviços

| Serviço | Container | Imagem | Função |
|---------|-----------|--------|--------|
| `db` | `traderia_db` | `postgres:16-alpine` | Banco principal |
| `cache` | `traderia_redis` | `redis:7-alpine` | Cache do relatório do dia e limites de login |
| `backend` | `traderia_backend` | construída de `backend/Dockerfile` | API FastAPI e agendador |
| `opencode` | `traderia_opencode` | construída de `docker/opencode/` | IA local (Ollama) |
| `litellm` | `traderia_litellm` | `ghcr.io/berriai/litellm` | Gateway que unifica as IAs |
| `nginx` | `traderia_nginx` | construída de `frontend/Dockerfile` | Site React compilado, HTTPS e proxy para a API |
| `cloudflared` | `traderia_cloudflared` | `cloudflare/cloudflared` | Túnel público; **só sobe com `--profile tunnel`** |

**Ordem de subida:**
1. `db` e `cache`, que precisam ficar saudáveis primeiro;
2. `backend`;
3. `nginx`.

O `litellm` espera o `opencode`.

## Portas

| Onde | Porta | Quem usa |
|------|-------|----------|
| Seu computador | **80** | nginx (redireciona para 443) |
| Seu computador | **443** | nginx (site e API) |
| Rede interna | 8000 | backend |
| Rede interna | 5432 | PostgreSQL |
| Rede interna | 6379 | Redis |
| Rede interna | 11434 | Ollama |
| Rede interna | 4000 | LiteLLM |

Os serviços internos **não são acessíveis** do seu computador nem da internet. Para depurar, use o arquivo de desenvolvimento, que os publica só em `127.0.0.1`:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

Para mudar a porta do site (por exemplo, se a 443 estiver ocupada), edite o serviço `nginx` no `docker-compose.yml`:

```yaml
    ports:
      - "8080:80"
      - "8443:443"
```

## Comunicação entre os serviços

Todos ficam na rede `traderia_network`, onde cada serviço é encontrado pelo nome:

| Quem fala | Com quem | Como |
|-----------|----------|------|
| nginx | backend | `http://backend:8000` |
| backend | PostgreSQL | `DATABASE_URL=postgresql+asyncpg://…@db:5432/traderia_db` (montada pelo compose a partir do `.env`) |
| backend | Redis | `REDIS_URL=redis://:…@cache:6379/0` |
| backend | LiteLLM | `http://litellm:4000` |
| backend | Ollama | `http://opencode:11434` |
| cloudflared | nginx | `https://nginx:443` |

## Volumes (dados que sobrevivem a reinícios)

| Volume | Conteúdo |
|--------|----------|
| `postgres_data` | Todo o banco: relatórios, carteiras, usuários e aceites |
| `opencode_data` | Modelos de IA baixados (evita baixar de novo) |

O nome real leva o nome da pasta na frente (ex.: `traderia_postgres_data`). Veja com `docker volume ls`.

| Comando | Efeito nos dados |
|---------|------------------|
| `docker compose down` | Mantém os volumes |
| `docker compose down -v` | **Apaga os volumes**: o banco e os modelos somem |

Faça backup antes de qualquer `-v` ([DATABASE.md](DATABASE.md)).

## Comandos

### Subir e atualizar

```bash
docker compose up -d                         # sobe tudo
docker compose up -d --build                 # reconstrói as imagens e sobe
docker compose up -d --build backend nginx   # só o que muda com o código
```

### Ver o estado e os logs

```bash
docker compose ps                     # estado e saúde (healthy/unhealthy)
docker compose logs -f backend        # acompanha o backend (Ctrl+C sai)
docker compose logs --tail 100 nginx  # últimas 100 linhas do nginx
docker stats                          # CPU e memória de cada container
```

### Reiniciar e parar

```bash
docker compose restart backend        # reinicia um serviço
docker compose stop                   # para sem remover
docker compose down                   # para e remove os containers (dados ficam)
```

### Entrar num container

```bash
docker compose exec backend sh
docker compose exec db psql -U market_user -d traderia_db
```

### Tarefas úteis

```bash
docker compose exec backend python -m backend.scripts.run_pipeline          # análise agora
docker compose exec backend python -m backend.scripts.reserve_seed --status # banco reserva
```

## Saúde dos serviços

| Serviço | Verificação |
|---------|-------------|
| `db` | `pg_isready` |
| `cache` | `redis-cli ping` |
| `backend` | `GET /health` a cada 30 s |
| `litellm` | `GET /health` |

Teste manual: `curl -k https://localhost/health` deve responder `{"status":"ok"}`.

## Imagens

- **backend:** Python 3.13 slim, roda como usuário sem privilégios (`traderia`) e copia só `backend/` e `MLOPS/`.
- **nginx:** build em duas etapas. A primeira usa Node 22 e roda `npm run build`; a segunda usa `nginx:1.31.0-alpine` e roda como o usuário `appuser` (uid 1001).
- **opencode:** Ollama. Baixa os modelos de `OLLAMA_MODELS` na primeira subida.

O `.dockerignore` deixa fora do contexto de build:
- `.env`;
- backups (`backup/`);
- certificados;
- `node_modules`;
- documentação.

## Limpeza segura

```bash
docker image prune        # remove imagens sem uso (não toca nos volumes)
docker builder prune      # limpa o cache de build
```

Evite `docker system prune --volumes`: ele apaga volumes sem uso, o que pode incluir o banco se os containers estiverem parados.
