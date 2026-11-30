# TraderIA

**Inteligência de mercado com várias IAs, num painel só.** Todo dia útil, a TraderIA coleta os índices de 12 bolsas, lê as notícias de cada país, roda um screener técnico e pede a várias IAs uma análise do dia. O resultado vira um consenso, com nível de confiança, os melhores ativos de cada mercado e o histórico para comparar.

> **Ferramenta educacional.** Não é corretora nem consultoria, não executa ordens e não faz recomendação de investimento. Nunca pede dinheiro, Pix ou senhas de banco.

![Painel da TraderIA](docs/img/painel.jpg)

---

## Sumário

1. [O que a TraderIA faz](#o-que-a-traderia-faz)
2. [Começo rápido (5 passos)](#começo-rápido-5-passos)
3. [Usuários e senhas](#usuários-e-senhas)
4. [Docker: comandos do dia a dia](#docker-comandos-do-dia-a-dia)
5. [Acesso pela internet (túnel Cloudflare)](#acesso-pela-internet-túnel-cloudflare)
6. [Arquitetura](#arquitetura)
7. [Estrutura do projeto](#estrutura-do-projeto)
8. [Testes](#testes)
9. [Problemas comuns](#problemas-comuns)
10. [Documentação completa](#documentação-completa)
11. [Acesso da Demo](#demo)

---

## O que a TraderIA faz

**Problema:** acompanhar várias bolsas ao mesmo tempo exige abrir dezenas de sites, ler notícias em várias línguas e cruzar indicadores na mão. Uma IA sozinha erra, e é difícil saber quando confiar nela.

**Solução:** a TraderIA junta tudo num painel e compara a opinião de várias IAs. Quando elas concordam, a confiança sobe; quando discordam, o painel mostra isso.

**Para quem:** estudantes de mercado financeiro, investidores pessoa física que querem uma visão geral rápida e desenvolvedores interessados em sistemas com múltiplas IAs.

### Funcionalidades

| Área | O que oferece |
|------|---------------|
| **Painel** | Consenso das IAs (otimista, neutro ou pessimista), confiança e o índice principal das 12 bolsas com mini gráficos. |
| **Mercados** | Gráfico de velas ou linha, médias, volume, MACD, Bandas de Bollinger, volatilidade e "Análise do período" com estatísticas. Notícias e Screener de cada país. |
| **Screener** | Todas as ações da lista de cada bolsa principal analisadas por IA. As 5 mais fortes têm a análise completa (IA local + IAs por API); as demais, as IAs por API. |
| **Melhores ativos** | Os ativos com melhor pontuação em cada mercado, do 1º ao último, com entrada, stop e alvos. |
| **Backtest** | Confere como as recomendações passadas se saíram até hoje. |
| **Histórico** | Qualquer dia analisado, com as notícias e o Screener daquele dia. Vem com cerca de 11 meses de análises no **banco reserva** (os dias simulados aparecem marcados). |
| **Carteiras** | Ações, poupança, CDB e CDI; comparação de carteiras; simulação de Monte Carlo; preço médio, lotes, desdobramentos e proventos. |
| **Desempenho e Custos** | Taxa de sucesso, tempo de resposta e custo de cada IA. |
| **Minhas IAs** | Cada pessoa conecta a própria chave de IA (cifrada; a tela mostra só os 4 últimos caracteres). Ela entra no consenso, no Screener, nos Melhores ativos e nas notícias, com o nome escolhido. |
| **Administração** | Usuários, carteiras de todos, comparação com o índice e um assistente de IA com limites de segurança. |
| **LGPD** | Termos de Uso, Política de Privacidade, Aviso de Riscos, aceite registrado e "Meus dados" (baixar ou apagar tudo). |

**Bolsas acompanhadas (todas com análise das IAs e resumo das notícias):** Brasil, EUA, Alemanha, Inglaterra, Japão e Turquia, que também têm Screener e Melhores ativos, mais França, Hong Kong, Índia, Canadá, Coreia do Sul e Austrália.

### Diferenciais

- **Várias IAs, um consenso:** DeepSeek, Groq, Mistral, Gemini, OpenRouter, Claude e OpenAI, unificadas pelo gateway LiteLLM.
- **Funciona sem pagar nada:** se nenhuma chave de IA for configurada, usa a IA local (Ollama, modelo `qwen2.5:3b`) que sobe junto com o sistema.
- **Tudo em Docker:** um comando sobe banco, cache, IA local, backend e site com HTTPS.
- **Segurança de verdade:** login com JWT, senhas só como hash bcrypt, limites de requisição por IP no nginx, cabeçalhos de segurança (CSP) e serviços internos fora da internet.

### Tecnologias

| Camada | Tecnologia |
|--------|------------|
| Frontend | React 19, Vite, TanStack Query, Framer Motion, gráficos SVG próprios |
| Backend | Python 3.13, FastAPI, SQLAlchemy 2 (assíncrono), APScheduler |
| Dados | PostgreSQL 16, Redis 7, yfinance, Banco Central (SGS), feeds RSS |
| IA | LiteLLM (gateway), Ollama (IA local), clientes diretos por provedor |
| Infra | Docker Compose, nginx (HTTPS, limites, CSP), Cloudflare Tunnel |

### Telas

| Mercados | Histórico |
|----------|-----------|
| ![Aba Mercados: gráfico, indicadores e análise do período](docs/img/mercados.jpg) | ![Histórico de 1 ano com dias reais e simulados](docs/img/historico.jpg) |
| **Melhores ativos** | **Login** |
| ![Melhores ativos do 1º ao último mercado](docs/img/melhores-ativos.jpg) | ![Tela de login](docs/img/login.jpg) |

---

## Começo rápido (5 passos)

**Você precisa de:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/macOS) ou Docker Engine + Compose v2 (Linux), [Git](https://git-scm.com/) e cerca de **10 GB livres** em disco (a IA local ocupa ~2,2 GB). No Windows, use o **Git Bash** (vem com o Git) para os scripts `.sh`.

### 1. Baixe o projeto

```bash
git clone <URL-deste-repositório> traderia
cd traderia
```

### 2. Crie o arquivo de configuração

```bash
cp .env.example .env            # Linux, macOS ou Git Bash
```
```powershell
Copy-Item .env.example .env     # PowerShell
```

### 3. Preencha o `.env` (mínimo obrigatório)

Abra o `.env` num editor e troque estes valores:

| Variável | O que colocar | Como gerar |
|----------|---------------|------------|
| `SECRET_KEY` | Texto aleatório longo | `python -c "import secrets; print(secrets.token_hex(32))"` |
| `POSTGRES_PASSWORD` | Uma senha forte | Invente ou gere como acima |
| `REDIS_PASSWORD` | Outra senha forte | Invente ou gere como acima |
| `LITELLM_MASTER_KEY` | Texto aleatório | Mesmo comando da `SECRET_KEY` |
| `ADMIN_PASSWORD_HASH` | Hash da sua senha de login | Veja [Usuários e senhas](#usuários-e-senhas) |

As chaves de IA são opcionais. Sem elas, a IA local é usada. Deixe a chave vazia sem comentário na mesma linha (o Docker passaria o comentário como valor).

### 4. Gere o certificado HTTPS local

```bash
bash scripts/generate-certs.sh localhost
```

Isso cria `nginx/certs/cert.pem` e `key.pem` (autoassinados, válidos por 1 ano). Eles nunca vão para o Git.

### 5. Suba tudo

```bash
docker compose up -d --build
```

A primeira vez demora (baixa imagens e o modelo de IA). Depois abra **https://localhost**. O navegador vai avisar que o certificado é autoassinado: clique em "Avançado" e "Continuar". Entre com o usuário e a senha que você configurou.

Pronto. A análise do dia roda sozinha **de segunda a sexta às 10h19 (horário de Brasília)**. Até lá, o painel mostra o último dia do banco reserva, marcado como simulado.

> Passo a passo detalhado, com Windows, Linux e macOS: [docs/INSTALLATION.md](docs/INSTALLATION.md).

---

## Usuários e senhas

A TraderIA **não vem com senha pronta**: cada instalação define a sua. A senha nunca fica em texto no `.env`, só o hash bcrypt.

### Usuário principal

1. Gere o hash da sua senha (o comando pede a senha sem mostrá-la):

   ```bash
   docker run --rm -it python:3.13-slim sh -c "pip -q install bcrypt && python -c \"import bcrypt,getpass; print(bcrypt.hashpw(getpass.getpass('Senha: ').encode(), bcrypt.gensalt()).decode())\""
   ```

2. No `.env`, coloque o usuário e o hash **entre aspas simples** (o hash tem `$`):

   ```dotenv
   ADMIN_USER=admin
   ADMIN_PASSWORD_HASH='$2b$12$...cole-aqui...'
   ```

3. Aplique: `docker compose up -d backend`.

### Painel de administração

O menu **Administração** aparece só para um usuário chamado exatamente **`administrator`**. Para criá-lo (o comando pede a senha sem mostrar):

```bash
docker compose exec backend python -c "import asyncio,getpass; from backend.admin.service import create_user; print(asyncio.run(create_user('administrator', getpass.getpass('Senha: '), is_admin=True)))"
```

Pela Administração você cria, desativa e troca a senha de outros usuários.

### Níveis de acesso

| Quem | Pode |
|------|------|
| Sem login | Ver a tela de login, os Termos e a Política de Privacidade |
| Usuário logado | Usar todo o painel, as carteiras dele e as IAs dele |
| `administrator` | Tudo acima, mais o menu Administração |

**Regras de segurança do login:**
- Trocar a senha ou desativar alguém derruba as sessões abertas dessa pessoa.
- Usuário apagado não entra mais.
- Se o banco cair, só o usuário do `.env` (`ADMIN_USER`) entra.

> **Nunca** publique o `.env`, hashes ou senhas. Guarde as credenciais reais da sua instalação num arquivo local como `ACESSO.local.md`; o `.gitignore` já impede que ele vá para o Git.

---

## Docker: comandos do dia a dia

| Para | Comando |
|------|---------|
| Subir tudo | `docker compose up -d` |
| Subir depois de mudar o código | `docker compose up -d --build backend nginx` |
| Ver o estado | `docker compose ps` |
| Ver logs do backend | `docker compose logs -f backend` |
| Reiniciar um serviço | `docker compose restart backend` |
| Parar tudo (mantém os dados) | `docker compose down` |
| Rodar a análise agora, sem esperar as 10h19 | `docker compose exec backend python -m backend.scripts.run_pipeline` |

| Serviço | Para que serve | Porta no seu computador |
|---------|----------------|-------------------------|
| `nginx` | Site e HTTPS; repassa `/api` ao backend | **80** (vira 443) e **443** |
| `backend` | API FastAPI e agendador | interna (8000) |
| `db` | PostgreSQL | interna (5432) |
| `cache` | Redis | interna (6379) |
| `opencode` | IA local (Ollama) | interna (11434) |
| `litellm` | Gateway das IAs | interna (4000) |
| `cloudflared` | Túnel público (só quando você liga) | nenhuma |

Banco, cache e IAs **não ficam expostos** no seu computador. Os dados ficam nos volumes `postgres_data` e `opencode_data`.

> **Cuidado:** `docker compose down -v` **apaga o banco**. Faça backup antes ([docs/DATABASE.md](docs/DATABASE.md)).

Mais detalhes: [docs/DOCKER.md](docs/DOCKER.md).

---

## Acesso pela internet (túnel Cloudflare)

O túnel cria um endereço público `https://….trycloudflare.com` que aponta para o seu site, **sem abrir portas no roteador** e sem conta na Cloudflare.

```bash
./scripts/tunnel.sh up       # liga e mostra a URL
./scripts/tunnel.sh url      # mostra a URL atual
./scripts/tunnel.sh renew    # gera uma URL nova
./scripts/tunnel.sh down     # desliga (o site continua local)
```

No Windows sem Git Bash, o equivalente direto:

```powershell
docker compose --profile tunnel up -d cloudflared
docker logs traderia_cloudflared 2>&1 | Select-String trycloudflare.com
docker compose --profile tunnel stop cloudflared
```

**Antes de ligar:**
- Configure uma senha forte.
- Preencha os campos `LEGAL_*` do `.env`.
- Lembre que a URL é pública: qualquer pessoa com ela chega à tela de login.

A URL do túnel rápido muda a cada reinício. Para um endereço fixo com domínio próprio, veja [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## Arquitetura

```mermaid
flowchart LR
    U[Navegador] -->|HTTPS 443| N[nginx<br/>site React + proxy]
    T[cloudflared<br/>túnel opcional] -->|https://nginx:443| N
    N -->|/api, /auth| B[backend<br/>FastAPI + agendador]
    B --> P[(PostgreSQL<br/>relatórios, carteiras, usuários)]
    B --> R[(Redis<br/>cache do dia)]
    B --> L[LiteLLM<br/>gateway de IAs]
    L --> O[Ollama<br/>IA local]
    L --> X[IAs na nuvem<br/>DeepSeek, Groq, Mistral, Gemini...]
    B --> Y[Fontes públicas<br/>yfinance, Banco Central, RSS]
```

**Como a análise diária acontece:**
1. Às 10h19 (seg–sex), o agendador dispara o pipeline.
2. O backend coleta índices (yfinance) e notícias (RSS) das 12 bolsas.
3. Calcula a volatilidade e roda o Screener e os Melhores ativos.
4. Pede a análise a cada IA disponível, em duas rodadas (6 mercados principais e 6 extras), e junta tudo num consenso.
5. Grava no PostgreSQL e deixa o resultado no cache (Redis).
6. O site lê pelo `/api/v1/dashboard`.

Detalhes: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Estrutura do projeto

```text
.
├── backend/                 API FastAPI (Python)
│   ├── admin/               Administração e assistente de IA
│   ├── ai_engine/           Clientes de IA, orquestrador e consenso
│   ├── analytics/           Volatilidade e backtest
│   ├── api/                 Rotas HTTP e login (JWT)
│   ├── collectors/          Cotações, notícias, Screener e Melhores ativos
│   ├── data/reserva/        Banco reserva (análises passadas, comprimido)
│   ├── db/                  Conexão com PostgreSQL e Redis
│   ├── legal/               LGPD: termos, aceite, exportar e apagar dados
│   ├── models/              Tabelas (SQLAlchemy)
│   ├── portfolio/           Motor das carteiras (Decimal, CDI, Monte Carlo)
│   ├── reserve/             Carregamento do banco reserva
│   ├── scripts/             Tarefas de linha de comando
│   └── tests/               Testes (pytest)
├── frontend/                Site em React (Vite); o Dockerfile gera a imagem do nginx
├── MLOPS/                   Controle de custo das chamadas de IA
├── docker/opencode/         Imagem da IA local (Ollama)
├── litellm/config.yaml      Rotas e fallbacks do gateway de IAs
├── nginx/nginx.conf         HTTPS, proxy, limites e cabeçalhos de segurança
├── scripts/                 Certificados HTTPS e túnel Cloudflare
├── docs/                    Documentação detalhada
├── docker-compose.yml       Todos os serviços
├── docker-compose.dev.yml   Extra para desenvolvimento (portas só em 127.0.0.1)
└── .env.example             Modelo de configuração (copie para .env)
```

---

## Testes

```bash
# Backend (dentro de um container com o código montado)
docker run --rm -v "$(pwd):/src" -w /src --entrypoint sh traderia-backend \
  -c "pip install -q -r backend/requirements-dev.txt && python -m pytest backend/tests -q"

# Frontend
cd frontend
npm ci
npm test -- --run
npm run build
```

`traderia-backend` é o nome da imagem que o `docker compose build backend` cria. Ele usa o nome da pasta: se você clonou em `traderia`, a imagem se chama `traderia-backend`. Veja com `docker images`.

---

## Problemas comuns

| Sintoma | Causa provável | Solução |
|---------|----------------|---------|
| `port is already allocated` (80 ou 443) | Outro programa usa a porta | Feche o programa (IIS, Skype, outro nginx) ou mude as portas do `nginx` no `docker-compose.yml` |
| `POSTGRES_PASSWORD is required` | Falta o `.env` ou a variável | Faça o passo 2 e 3 do começo rápido |
| nginx reinicia sem parar | Faltam os certificados | Rode `bash scripts/generate-certs.sh localhost` |
| Página 502 Bad Gateway | Backend ainda subindo ou caiu | `docker compose logs backend`; espere ficar `healthy` em `docker compose ps` |
| "Usuário ou senha incorretos" | Hash errado ou sem aspas no `.env` | Gere o hash de novo e coloque entre aspas simples |
| Painel sem dados | Primeira análise ainda não rodou | O banco reserva aparece em segundos; a análise real roda nos dias úteis às 10h19 |
| Túnel sem URL | Limite da Cloudflare (429) | Espere alguns minutos e rode `./scripts/tunnel.sh renew` |

Lista completa: [docs/INSTALLATION.md#solução-de-problemas](docs/INSTALLATION.md#solução-de-problemas).

---

## Documentação completa

| Documento | Conteúdo |
|-----------|----------|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Instalação passo a passo, desenvolvimento local e solução de problemas |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Componentes, fluxo da análise e decisões técnicas |
| [docs/DOCKER.md](docs/DOCKER.md) | Serviços, volumes, portas, rede e comandos |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Publicação, túnel temporário e permanente, domínio próprio |
| [docs/API.md](docs/API.md) | Todos os endpoints, com exemplos |
| [docs/DATABASE.md](docs/DATABASE.md) | Tabelas, backup, restauração, rollback e mudanças de estrutura |
| [docs/SECURITY.md](docs/SECURITY.md) | Segredos, login, rede, LGPD e checklist antes de publicar |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Como contribuir: ambiente, branches, testes e pull requests |

## Demo
Para acessar a demonstração no site **[traderia.com.br](https://www.google.com/search?q=https://traderia.com.br)**, utilize as credenciais abaixo conforme o perfil desejado:

| Perfil de Acesso | Usuário | Senha |
| --- | --- | --- |
| **Usuário Comum** | `admin` | `traderia` |
| **Administrador** | `administrator` | `Dr.Doom45@` |

> **Nota:** Caso o site esteja fora do ar no momento do acesso, abra uma *issue* no repositório para que nossa equipe técnica possa restabelecer o serviço o quanto antes e garantir uma ótima experiência.
