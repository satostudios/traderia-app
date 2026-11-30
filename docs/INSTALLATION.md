# Instalação

Este guia leva uma máquina "zerada" até a TraderIA rodando em `https://localhost`. Siga na ordem.

## 1. Pré-requisitos

| Ferramenta | Versão | Onde baixar |
|------------|--------|-------------|
| Docker Desktop (Windows/macOS) ou Docker Engine (Linux) | com Compose v2 (`docker compose version`) | https://www.docker.com |
| Git | qualquer recente | https://git-scm.com |
| Git Bash (só Windows) | vem com o Git | — |

**Recursos da máquina (recomendado):** 4 núcleos, 8 GB de RAM e 10 GB livres em disco. A IA local (`qwen2.5:3b`) ocupa cerca de 2,2 GB e usa memória enquanto responde.

**Só para desenvolver fora do Docker:** Python 3.13 e Node.js 22.

Confira:

```bash
docker --version
docker compose version
git --version
```

## 2. Baixar o projeto

```bash
git clone <URL-deste-repositório> traderia
cd traderia
```

## 3. Configurar o `.env`

```bash
cp .env.example .env                # Linux, macOS, Git Bash
```
```powershell
Copy-Item .env.example .env         # PowerShell
```

Abra o `.env` e preencha **pelo menos**:

| Variável | Obrigatória | Para que serve |
|----------|-------------|----------------|
| `SECRET_KEY` | sim | Assina os logins (JWT). Gere: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `POSTGRES_PASSWORD` | sim | Senha do banco |
| `REDIS_PASSWORD` | sim | Senha do cache |
| `LITELLM_MASTER_KEY` | sim | Protege o gateway de IAs (gere como a `SECRET_KEY`) |
| `ADMIN_USER` / `ADMIN_PASSWORD_HASH` | sim | Seu login (veja a seção 4) |
| Chaves de IA (`GROQ_API_KEY` etc.) | não | Mais IAs no consenso; sem elas, usa a IA local |
| `LEGAL_*` | antes de abrir ao público | Quem opera o site, para os Termos e a Privacidade |

Sem Python no computador? Gere a chave com Docker:

```bash
docker run --rm python:3.13-slim python -c "import secrets; print(secrets.token_hex(32))"
```

## 4. Criar o seu login

1. Gere o hash da senha (ela não aparece na tela enquanto você digita):

   ```bash
   docker run --rm -it python:3.13-slim sh -c "pip -q install bcrypt && python -c \"import bcrypt,getpass; print(bcrypt.hashpw(getpass.getpass('Senha: ').encode(), bcrypt.gensalt()).decode())\""
   ```

2. Cole no `.env`, **entre aspas simples**:

   ```dotenv
   ADMIN_USER=admin
   ADMIN_PASSWORD_HASH='$2b$12$...'
   ```

Sem as aspas, o Docker tenta interpretar os `$` do hash e o login falha.

## 5. Certificado HTTPS local

O nginx só sobe com um certificado em `nginx/certs/`. Para uso local, gere um autoassinado:

```bash
bash scripts/generate-certs.sh localhost
```

No Windows, rode no Git Bash. O script usa o `openssl` do Git Bash e o Docker para ajustar o dono da chave.

**Sem Git Bash?** Use só o Docker (PowerShell, na pasta do projeto):

```powershell
docker run --rm -v "${PWD}/nginx/certs:/c" alpine:3 sh -c "apk add -q openssl && openssl req -x509 -nodes -newkey rsa:2048 -days 365 -subj /CN=localhost -keyout /c/key.pem -out /c/cert.pem && chown 1001:1001 /c/key.pem && chmod 600 /c/key.pem"
```

## 6. Subir

```bash
docker compose up -d --build
docker compose ps
```

Espere `traderia_backend` aparecer como `healthy`. Na primeira vez:
- o Ollama baixa o modelo de IA (alguns minutos, conforme a internet);
- o backend cria as tabelas e carrega o banco reserva (cerca de 11 meses de análises passadas).

## 7. Acessar

Abra **https://localhost**. O navegador avisa que o certificado é autoassinado: clique em "Avançado" e "Continuar para localhost". Entre com o login da seção 4.

No primeiro acesso, a TraderIA mostra os Termos de Uso e a Política de Privacidade. Leia e aceite para continuar.

## 8. Primeira análise

A análise roda sozinha **de segunda a sexta às 10h19 (Brasília)**. Para rodar agora:

```bash
docker compose exec backend python -m backend.scripts.run_pipeline
```

Leva alguns minutos (depende das IAs configuradas).

---

## Desenvolvimento local (com recarregamento automático)

### Frontend com Vite

Com os containers rodando:

```bash
cd frontend
npm ci
npm run dev
```

Abra http://localhost:5173. O Vite repassa `/api` e `/auth` para `https://localhost` (o nginx do Docker). As mudanças nos arquivos `.jsx` aparecem na hora.

### Backend exposto para depuração

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

Isso publica, **só em 127.0.0.1**:
- backend em http://localhost:8000 (com `/docs`, a documentação interativa da API);
- PostgreSQL em 5432;
- Redis em 6379.

Também liga `ENVIRONMENT=development`, que habilita a rota `/run-now`.

### Testes

```bash
# Backend
docker run --rm -v "$(pwd):/src" -w /src --entrypoint sh traderia-backend \
  -c "pip install -q -r backend/requirements-dev.txt && python -m pytest backend/tests -q"

# Frontend
cd frontend && npm test -- --run && npm run build
```

No PowerShell, troque `$(pwd)` por `${PWD}`. O nome da imagem (`traderia-backend`) vem da pasta do projeto; confira com `docker images`.

---

## Solução de problemas

### Porta 80 ou 443 ocupada
**Sintoma:** `Bind for 0.0.0.0:443 failed: port is already allocated`.
**Solução:** descubra quem usa a porta e feche:
- Windows: `netstat -ano | findstr :443`
- Linux/macOS: `sudo lsof -i :443`

Ou troque o mapeamento do `nginx` no `docker-compose.yml` (por exemplo, `"8443:443"`) e acesse `https://localhost:8443`.

### Variável obrigatória ausente
**Sintoma:** `POSTGRES_PASSWORD is required` ou `REDIS_PASSWORD is required`.
**Solução:** confira se o `.env` existe na raiz e tem os valores preenchidos.

### nginx não sobe
**Sintoma:** `traderia_nginx` reinicia sem parar; o log mostra `cannot load certificate` ou `Permission denied`.
**Solução:** gere os certificados (seção 5). A chave precisa pertencer ao usuário 1001 do container; os dois comandos da seção 5 já fazem isso.

### Erro 502 Bad Gateway
**Causa:** o nginx não conseguiu falar com o backend.
**Solução:**
1. `docker compose ps`: o backend está `healthy`?
2. `docker compose logs --tail 100 backend`: procure `Traceback` ou erro de conexão.
3. Se você recriou só o backend, reinicie o nginx: `docker compose restart nginx`. O nginx guarda o endereço interno do backend ao subir e pode continuar apontando para o container antigo.

### Login recusado
- **"Usuário ou senha incorretos":** gere o hash de novo e coloque entre aspas simples.
- **"Usuário desativado":** reative pelo menu Administração.
- **"Login temporariamente indisponível" (503):** o banco não respondeu. Veja `docker compose logs db`. Só o `ADMIN_USER` entra enquanto o banco estiver fora.
- **Muitas tentativas:** o nginx limita o login a 5 por minuto por IP. Espere um minuto.

### Erro de conexão com o banco
**Sintoma:** o backend loga `connection refused` ou `password authentication failed`.
**Solução:**
- Confira `POSTGRES_USER`/`POSTGRES_PASSWORD`.
- **Atenção:** o PostgreSQL só usa a senha do `.env` na **primeira** criação do volume. Se você trocou a senha depois, ou volte a senha antiga, ou troque dentro do banco (`ALTER USER ... PASSWORD ...`).

### Frontend não fala com o backend
- **Pelo Docker (https://localhost):** veja a aba Rede do navegador. Um 401 significa login expirado (saia e entre); um 429 significa limite de requisições (espere alguns segundos).
- **Pelo Vite (localhost:5173):** os containers precisam estar rodando, porque o Vite repassa para `https://localhost`.

### Dados sumiram depois de reiniciar
Os dados ficam no volume `postgres_data`. Eles só somem com `docker compose down -v` ou apagando o volume. Restaure o backup ([DATABASE.md](DATABASE.md)).

### Mudança no banco não aparece / erro de coluna
O sistema cria tabelas novas sozinho, mas **não altera** tabelas existentes. Veja "Mudanças de estrutura" em [DATABASE.md](DATABASE.md).

### Túnel não gera URL
A Cloudflare limita túneis rápidos (erro 429). Espere alguns minutos e rode `./scripts/tunnel.sh renew`. Os logs ficam em `./scripts/tunnel.sh logs`.

### A IA local demora ou falha
Na primeira vez, o modelo ainda está baixando: acompanhe com `docker compose logs -f opencode`. Em máquinas com pouca RAM, mantenha só o `qwen2.5:3b` em `OLLAMA_MODELS`.
