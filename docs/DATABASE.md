# Banco de dados

## Visão geral

| Item | Valor |
|------|-------|
| SGBD | PostgreSQL 16 (imagem `postgres:16-alpine`) |
| Banco | `traderia_db` |
| Usuário | `POSTGRES_USER` do `.env` (padrão `market_user`) |
| Conexão do backend | `postgresql+asyncpg://…@db:5432/traderia_db`, montada pelo `docker-compose.yml` a partir do `.env` |
| Onde ficam os dados | Volume Docker `postgres_data` |
| Acesso de fora | Nenhum. Em desenvolvimento, `docker-compose.dev.yml` publica a 5432 só em `127.0.0.1` |

O backend usa SQLAlchemy 2 assíncrono (`backend/db/postgres.py`). O Redis guarda só cache (o relatório do dia e os contadores de login) e pode ser apagado sem perda.

## Tabelas

| Grupo | Tabelas | Conteúdo |
|-------|---------|----------|
| Análises | `daily_reports`, `ai_responses`, `best_tips`, `backtest_snapshots` | Relatório diário completo (JSONB), resposta de cada IA, Melhores ativos e cache do backtest |
| Usuários | `app_users`, `user_ai_providers` | Usuários criados pelo Admin (senha só como hash) e IAs cadastradas (chave cifrada) |
| Carteiras | `portfolios`, `pf_*` (operações, proventos, poupança, CDB, fluxos, eventos, ativos, séries, auditoria…) | Tudo das carteiras, por dono |
| LGPD | `legal_acceptances` | Quem aceitou qual versão dos termos e quando |
| Banco reserva | `reserve_imports` | O que o banco reserva já carregou (permite desfazer) |

## Criação das tabelas

**Não há ferramenta de migrations** (como o Alembic). Ao subir, o backend roda `Base.metadata.create_all`. Esse comando:
- **cria** as tabelas que ainda não existem;
- **não altera** tabelas existentes (não adiciona nem muda colunas).

Numa instalação nova, basta subir o sistema. As tabelas aparecem sozinhas.

## Dados iniciais (seeds)

- **Banco reserva:** ao subir, cerca de 11 meses de relatórios, respostas das IAs e Melhores ativos são carregados de `backend/data/reserva/`. Os dias simulados aparecem marcados na tela.
  - **Status:** `docker compose exec backend python -m backend.scripts.reserve_seed --status`
  - **Remover o que a reserva inseriu:** `... reserve_seed --rollback --yes`
  - **Desligar a carga automática:** `RESERVE_AUTOLOAD=false`
- **Dias simulados antigos sem "Medo (0–100)":** `docker compose exec backend python -m backend.scripts.fix_synthetic_volatility --apply` completa o índice com a mesma regra da análise real (sem `--apply`, só mostra o que mudaria).
- **Usuários extras:** os nomes em `AUTH_USERS` são criados no banco ao subir, se ainda não existirem.

---

## Backup

### Backup completo (formato nativo do PostgreSQL)

Gera um arquivo compactado com estrutura, dados, índices, constraints e sequences:

```bash
mkdir -p backup
docker compose exec -T db pg_dump -U market_user -d traderia_db -Fc -Z 9 --create > backup/database_full_AAAA-MM-DD.dump
```

No PowerShell, o `>` pode corromper arquivos binários. Gere dentro do container e copie:

```powershell
docker compose exec db pg_dump -U market_user -d traderia_db -Fc -Z 9 --create -f /tmp/backup.dump
docker cp traderia_db:/tmp/backup.dump backup/database_full_AAAA-MM-DD.dump
docker compose exec db rm /tmp/backup.dump
```

Usuários e permissões do servidor (sem os hashes de senha):

```bash
docker compose exec -T db pg_dumpall -U market_user --globals-only --no-role-passwords > backup/database_globals_AAAA-MM-DD.sql
```

### Verificar a integridade

```bash
# 1. Checksum (guarde junto do backup)
sha256sum backup/database_full_AAAA-MM-DD.dump > backup/SHA256SUMS
sha256sum -c backup/SHA256SUMS

# 2. O arquivo abre e lista os objetos?
docker compose exec -T db pg_restore --list < backup/database_full_AAAA-MM-DD.dump | head
```

No PowerShell, o checksum é: `Get-FileHash backup\database_full_AAAA-MM-DD.dump -Algorithm SHA256`.

### Onde guardar

- **Fora do Git:** a pasta `backup/` e os arquivos `*.dump`, `*.sql` e `*.bak` já estão no `.gitignore`.
- **Cópia extra:** guarde uma cópia em outro disco ou armazenamento seguro. O backup tem dados de usuários.

---

## Instância isolada para testes

Use uma instância isolada para testar uma restauração ou uma mudança de estrutura sem tocar no banco real:

```bash
docker run -d --name pg-teste -e POSTGRES_USER=market_user -e POSTGRES_PASSWORD=teste -e POSTGRES_DB=postgres postgres:16-alpine
docker cp backup/database_full_AAAA-MM-DD.dump pg-teste:/tmp/b.dump
docker exec pg-teste pg_restore -U market_user -d postgres --create --exit-on-error /tmp/b.dump
docker exec -it pg-teste psql -U market_user -d traderia_db        # confira os dados
docker rm -f pg-teste                                              # descarta ao final
```

Para comparar as contagens com o banco real, rode nos dois:

```sql
SELECT relname, n_live_tup FROM pg_stat_user_tables ORDER BY relname;
```

`n_live_tup` é aproximado. Para números exatos, use `SELECT count(*) FROM <tabela>;`.

---

## Restauração (substitui o banco atual)

**Atenção:** isto apaga o banco atual. Faça um backup dele antes.

```bash
docker compose stop backend nginx
docker compose exec db psql -U market_user -d postgres -c "DROP DATABASE traderia_db WITH (FORCE);"
docker cp backup/database_full_AAAA-MM-DD.dump traderia_db:/tmp/b.dump
docker compose exec db pg_restore -U market_user -d postgres --create --exit-on-error /tmp/b.dump
docker compose exec db rm /tmp/b.dump
docker compose up -d backend nginx
```

Confira com `docker compose logs backend` e abrindo o Histórico no site.

## Rollback

| Situação | Como voltar |
|----------|-------------|
| Uma mudança de código quebrou algo, mas o banco está bom | `git checkout <versão anterior>` e `docker compose up -d --build backend nginx` |
| Uma mudança alterou ou estragou dados | Restaure o último backup (seção anterior) |
| O banco reserva carregou algo indesejado | `docker compose exec backend python -m backend.scripts.reserve_seed --rollback --yes` |
| Dias simulados gerados pelo backfill | `docker compose exec backend python -m backend.scripts.backfill_synthetic_reports --rollback` |

---

## Mudanças de estrutura (no lugar de migrations)

Como o `create_all` não altera tabelas existentes, uma coluna nova num modelo precisa de SQL manual nas instalações que já existem.

1. **Faça backup** e teste tudo numa instância isolada antes.
2. Escreva o SQL dentro de uma transação:

   ```sql
   BEGIN;
   ALTER TABLE daily_reports ADD COLUMN exemplo TEXT;
   -- confira o resultado aqui
   COMMIT;   -- ou ROLLBACK; se algo estiver errado
   ```

3. Rode na instância isolada, depois no banco real:

   ```bash
   docker compose exec -T db psql -U market_user -d traderia_db -v ON_ERROR_STOP=1 < mudanca.sql
   ```

4. Atualize o modelo em `backend/models/`, suba o backend e rode os testes.
5. Documente a mudança no pull request.

### Cuidados durante refatorações

- Nunca rode `docker compose down -v` sem backup: ele apaga o volume do banco.
- Valores de dinheiro das carteiras são `NUMERIC`/`Decimal`. Não troque por `float`.
- `daily_reports.report_json` é JSONB, e a tela depende dos nomes das chaves.
- Os scripts `db_json_backup --import` e `pg_restore` substituem dados; use-os primeiro numa instância isolada.

## Recuperação do ambiente após uma falha

1. `docker compose ps` e `docker compose logs db` para entender o que caiu.
2. Se o volume está íntegro, `docker compose up -d` resolve.
3. Se o volume se perdeu: `docker compose up -d db`, espere ficar `healthy` e siga a "Restauração" com o último backup.
4. `docker compose up -d` para subir o resto e conferir o site.
