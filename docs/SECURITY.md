# Segurança

## Segredos

| Segredo | Onde fica | Nunca |
|---------|-----------|-------|
| `SECRET_KEY`, senhas do banco e do Redis, `LITELLM_MASTER_KEY` | `.env` | no Git, em prints ou em mensagens |
| Senha de login | só o hash bcrypt, em `ADMIN_PASSWORD_HASH` ou no banco | em texto em qualquer arquivo versionado |
| Chaves de IA do servidor | `.env` | no código |
| Chaves de IA dos usuários ("Minhas IAs") | banco, cifradas; a tela mostra só os 4 últimos caracteres | em logs |
| Certificados HTTPS | `nginx/certs/` | no Git |
| Backups | `backup/` | no Git, nem em repositório privado |
| Credenciais reais da sua instalação | um arquivo local como `ACESSO.local.md` | no Git |

O `.gitignore` já bloqueia `.env`, `*.local.md`, `ACESSO*.md`, `backup/`, `*.dump`, `*.sql`, `*.bak`, `nginx/certs/`, `*.pem` e `*.key`.

### O `.gitignore` não remove o que já foi versionado

Se um segredo entrou num commit, **troque o segredo** (gere outro) e remova o arquivo do índice:

```bash
git rm --cached caminho/do/arquivo
```

O valor antigo continua no histórico do Git, por isso a troca é obrigatória.

### Antes de cada commit

```bash
git status --short
git diff --cached | grep -nE "sk-|gsk_|AIza|BEGIN .*PRIVATE KEY|\\\$2[aby]\\\$" || echo "nada suspeito"
```

O projeto traz `.pre-commit-config.yaml`, que roda o gitleaks (busca de segredos), a detecção de chaves privadas e o bloqueio de arquivos acima de 500 KB. Para ativar: `pip install pre-commit && pre-commit install`.

## Login e sessões

- **JWT assinado com `SECRET_KEY`:** o access token dura 30 minutos e o refresh token, 7 dias.
- **Senhas só como hash bcrypt.**
- **O token só vale para usuário que existe e está ativo.** Trocar a senha ou desativar alguém derruba as sessões abertas dessa pessoa.
- **Se o banco cair,** só o `ADMIN_USER` do `.env` entra; os demais recebem 503.
- **Tentativas de login:** o nginx limita a 5 por minuto por IP, e o backend conta as falhas no Redis.
- **Administração:** só abre para o usuário `administrator`.

## Rede

- **Só o nginx fica exposto** (80 e 443). PostgreSQL, Redis, Ollama, LiteLLM e o backend ficam na rede interna do Docker.
- **HTTPS obrigatório:** a porta 80 só redireciona.
- **Cabeçalhos de segurança:**
  - `Content-Security-Policy` com nonce por requisição;
  - `X-Frame-Options: DENY`;
  - `X-Content-Type-Options: nosniff`;
  - `Referrer-Policy`.
- **Limites por IP:**
  - API: 30 por minuto;
  - login: 5 por minuto;
  - carteiras: 120 por minuto;
  - backtest: 60 por minuto.
- **Rotas de desenvolvimento:** `/docs`, `/redoc` e `/openapi.json` são bloqueadas pelo nginx. `/run-now` só existe com `ENVIRONMENT=development`.
- **Containers sem privilégios:** o backend roda como o usuário `traderia` e o nginx como `appuser`.

## LGPD

- **Documentos e aceite:** Termos de Uso, Política de Privacidade e Aviso de Riscos são aceitos na primeira entrada e a cada versão nova. O aceite fica registrado.
- **"Meus dados":** cada pessoa baixa tudo em JSON ou apaga a própria conta (é preciso digitar "EXCLUIR MEUS DADOS").
- **Retenção:**
  - o histórico de alterações das carteiras é apagado depois de `AUDIT_RETENTION_DAYS` (padrão: 5 anos);
  - os registros de acesso do servidor precisam de rotação no host (por exemplo, `logrotate` ou a opção `max-size` dos logs do Docker). O repositório não configura isso.
- **Operador:** preencha `LEGAL_*` antes de abrir ao público. Sem esses campos, as telas mostram "não informado".
- **Sem rastreadores:**
  - o site não usa analytics nem cookies de rastreamento;
  - a fonte é servida pelo próprio site;
  - cotações e notícias são buscadas pelo servidor.

## Checklist antes de expor na internet

- [ ] `ENVIRONMENT=production`
- [ ] Segredos fortes e únicos no `.env`
- [ ] Senhas fortes para o usuário principal e o `administrator`
- [ ] `LEGAL_*` preenchidos
- [ ] Backup recente e testado
- [ ] Só as portas 80 e 443 abertas (ou só o túnel)
- [ ] Rotação de logs configurada

## Como reportar uma vulnerabilidade

Não abra uma issue pública. Entre em contato diretamente com quem mantém o repositório, descrevendo o problema e como reproduzi-lo.
