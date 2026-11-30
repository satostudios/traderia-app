# Como contribuir

Obrigado por querer melhorar a TraderIA. Este guia mostra o caminho do código até o pull request.

## 1. Preparar o ambiente

1. Siga [docs/INSTALLATION.md](docs/INSTALLATION.md) até o site abrir em `https://localhost`.
2. Instale as dependências do frontend: `cd frontend && npm ci`.
3. Ative os verificadores antes do commit (opcional, recomendado):

   ```bash
   pip install pre-commit
   pre-commit install
   ```

## 2. Criar uma branch

Nunca trabalhe direto na `main`.

```bash
git checkout main
git pull
git checkout -b tipo/descricao-curta
```

Os tipos são `feat/` (funcionalidade), `fix/` (correção), `docs/` (documentação), `test/` (testes) e `chore/` (manutenção). Exemplo: `fix/grafico-velas-sem-dados`.

## 3. Reportar um problema

Abra uma issue com:
- o que você fez (passo a passo);
- o que esperava e o que aconteceu;
- logs relevantes (`docker compose logs --tail 100 backend`), **sem** senhas, tokens ou chaves;
- sistema operacional e versão do Docker.

Problemas de segurança não vão em issue pública: veja [docs/SECURITY.md](docs/SECURITY.md).

## 4. Corrigir um bug ou criar uma funcionalidade

- **Reproduza antes de corrigir.** De preferência, com um teste que falha.
- **Siga o estilo do arquivo que você está editando:** nomes, comentários em português e tamanho das funções.
- **Backend:**
  - rotas em `backend/api/`;
  - regras de negócio na pasta do domínio (`portfolio/`, `collectors/`, `legal/` …);
  - tabelas novas em `backend/models/`.
- **Dinheiro sempre em `Decimal`**, nunca `float`.
- **Frontend:**
  - componentes em `frontend/src/components/`;
  - funções auxiliares em arquivos `.js` separados (a regra `react-refresh/only-export-components` do ESLint exige isso).
- **Mudou a estrutura do banco?** Leia "Mudanças de estrutura" em [docs/DATABASE.md](docs/DATABASE.md) e descreva o SQL no pull request.
- **Mudou o comportamento?** Atualize o README e o documento de `docs/` correspondente no mesmo pull request.

## 5. Rodar os testes

Backend (pytest, dentro de um container com o código montado):

```bash
docker compose build backend
docker run --rm -v "$(pwd):/src" -w /src --entrypoint sh traderia-backend \
  -c "pip install -q -r backend/requirements-dev.txt && python -m pytest backend/tests -q"
```

Troque `traderia-backend` pelo nome que aparecer em `docker images`; ele vem da pasta do projeto. No PowerShell, use `${PWD}` no lugar de `$(pwd)`.

Frontend:

```bash
cd frontend
npm test -- --run     # testes (Vitest)
npm run build         # build de produção
npm run lint          # ESLint
```

Todo pull request deve manter os testes passando e trazer testes para o que mudou.

## 6. Fazer commits

- **Commits pequenos, cada um com uma ideia.**
- **Mensagem no formato `tipo: o que mudou`, em português.** Exemplo: `fix: gráfico de velas ignora dias sem abertura`.
- **Nunca inclua** `.env`, backups, certificados, `node_modules` ou dados reais. Confira com `git status` antes.

## 7. Enviar o pull request

```bash
git push -u origin tipo/descricao-curta
```

Abra o PR para a `main` descrevendo:
- **o problema e a solução**;
- **como testar**, passo a passo;
- **testes adicionados** e o resultado (`N passed`);
- **cuidados ao aplicar**: mudança de banco, variável nova no `.env.example` ou necessidade de novo login.

Depois do merge, atualize a sua `main` (`git checkout main && git pull`) e apague a branch.
