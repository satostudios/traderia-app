# Publicação e acesso externo

Este documento mostra como deixar a TraderIA acessível de fora da sua rede.

## Antes de publicar (checklist)

- [ ] `ENVIRONMENT=production` no `.env` (esconde `/docs` e `/run-now`).
- [ ] `SECRET_KEY`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD` e `LITELLM_MASTER_KEY` fortes e só seus.
- [ ] Senha de login forte (hash em `ADMIN_PASSWORD_HASH`).
- [ ] Campos `LEGAL_*` preenchidos (quem opera o site, contato e encarregado).
- [ ] Backup do banco feito ([DATABASE.md](DATABASE.md)).
- [ ] Rotação de logs configurada no servidor (a Política de Privacidade promete guardar os registros de acesso por 6 meses).

## Opção 1: túnel rápido da Cloudflare (temporário, gratuito, sem conta)

O serviço `cloudflared` do `docker-compose.yml` cria um túnel de **saída** até a Cloudflare.

**Como funciona:**
- Você recebe uma URL `https://<palavras-aleatórias>.trycloudflare.com`.
- Quem acessa essa URL chega ao seu nginx.
- Não é preciso abrir portas no roteador, IP fixo nem domínio.

```mermaid
flowchart LR
    V[Visitante] -->|HTTPS| E[Cloudflare]
    E -->|túnel de saída| C[cloudflared<br/>container]
    C -->|https://nginx:443| N[nginx]
    N --> B[backend]
```

O `cloudflared` roda **dentro** da rede do Docker e fala com `https://nginx:443`. Ele ignora o certificado autoassinado (`--no-tls-verify`), porque o HTTPS público é o da Cloudflare.

### Ligar, ver e desligar

Linux, macOS ou Git Bash:

```bash
./scripts/tunnel.sh up      # sobe e espera a URL aparecer (até 4 tentativas)
./scripts/tunnel.sh url     # mostra a URL atual
./scripts/tunnel.sh logs    # acompanha os logs
./scripts/tunnel.sh renew   # descarta o túnel e cria uma URL nova
./scripts/tunnel.sh down    # desliga o túnel (o site continua local)
```

PowerShell (sem o script):

```powershell
docker compose --profile tunnel up -d cloudflared
docker logs traderia_cloudflared 2>&1 | Select-String "trycloudflare.com"
docker compose --profile tunnel stop cloudflared
```

### Limitações do túnel rápido

- **A URL muda** sempre que o container reinicia.
- **Erro 429:** a Cloudflare limita a criação de túneis. O script já espera mais a cada tentativa; se falhar, aguarde alguns minutos e rode `renew`.
- **Uso:** é ótimo para demonstrações e testes. Para algo permanente, use a opção 2.

## Opção 2: túnel permanente com domínio próprio

Requisitos:
- uma conta gratuita na Cloudflare;
- um domínio gerenciado por ela.

Estes passos são da própria Cloudflare e rodam **fora** do `docker-compose.yml` deste projeto.

1. Instale o `cloudflared`: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
2. Faça login e crie o túnel:

   ```bash
   cloudflared tunnel login
   cloudflared tunnel create traderia
   cloudflared tunnel route dns traderia traderia.seudominio.com.br
   ```

3. Crie o arquivo de configuração (`~/.cloudflared/config.yml`):

   ```yaml
   tunnel: traderia
   credentials-file: /caminho/para/<ID-do-túnel>.json
   ingress:
     - hostname: traderia.seudominio.com.br
       service: https://localhost:443
       originRequest:
         noTLSVerify: true
     - service: http_status:404
   ```

4. Rode: `cloudflared tunnel run traderia`. Para iniciar junto com o sistema: `cloudflared service install`.

5. Para desligar, pare o serviço (`cloudflared service uninstall` ou Ctrl+C).

O arquivo de credenciais do túnel (`.json`) é um segredo: nunca o coloque no repositório.

## Opção 3: servidor próprio com domínio

1. Aponte o domínio (registro A) para o IP público do servidor.
2. Libere só as portas 80 e 443 no firewall.
3. Troque os certificados autoassinados por certificados válidos (por exemplo, Let's Encrypt). Grave como `nginx/certs/cert.pem` e `nginx/certs/key.pem`. A chave deve pertencer ao uid 1001 e ter permissão 600.
4. Em `nginx/nginx.conf`, troque `server_name localhost;` pelo seu domínio.
5. `docker compose up -d --build`.

## Cuidados de segurança ao expor

- **Exponha só o nginx.** Nunca publique as portas do PostgreSQL, do Redis, do Ollama ou do LiteLLM. O `docker-compose.dev.yml` publica essas portas só em `127.0.0.1` e é para desenvolvimento.
- **HTTPS sempre:** o nginx já redireciona 80 para 443 e envia cabeçalhos de segurança (CSP, X-Frame-Options e outros).
- **Login obrigatório:** todas as rotas de dados exigem login. As únicas públicas são a de login, `/health` e a dos textos legais.
- **Limites:** o nginx limita o login a 5 tentativas por minuto por IP e a API a 30 por minuto.
- **Administração:** só abre para o usuário `administrator`. Dê a ele uma senha diferente da do usuário principal.

## Atualizar uma instalação publicada

```bash
git pull
docker compose up -d --build backend nginx
docker compose ps
```

Faça backup antes de atualizar ([DATABASE.md](DATABASE.md)).
