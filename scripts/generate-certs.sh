#!/usr/bin/env bash
set -euo pipefail

CN="${1:-localhost}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT_DIR/nginx/certs"

# O container nginx roda como usuário não-root `appuser` (uid/gid 1001, ver
# frontend/Dockerfile). A chave privada fica 600 e precisa pertencer a esse uid,
# senão o nginx falha no boot com "Permission denied" ao ler o key.pem.
NGINX_UID="${NGINX_UID:-1001}"
NGINX_GID="${NGINX_GID:-1001}"
# Imagem usada apenas como "root descartável" para copiar/ajustar dono dos
# arquivos. É a mesma do serviço db, então normalmente já está no cache local.
INSTALL_IMAGE="${INSTALL_IMAGE:-postgres:16-alpine}"

if [[ ! "$NGINX_UID" =~ ^[0-9]+$ ]] || [[ ! "$NGINX_GID" =~ ^[0-9]+$ ]]; then
  echo "ERRO: NGINX_UID/NGINX_GID devem ser numéricos (recebido: ${NGINX_UID}:${NGINX_GID})." >&2
  exit 1
fi

# Não use `mkdir -p` sem tratar erro: em uma instalação antiga o Docker pode ter
# criado nginx/certs como root (bind mount), e o usuário comum não consegue
# escrever ali. Nesse caso geramos em /tmp e instalamos via container root.
mkdir -p "$DIR" 2>/dev/null || true
if [ ! -d "$DIR" ]; then
  echo "ERRO: não foi possível criar $DIR." >&2
  echo "      Rode com sudo ou crie manualmente: mkdir -p $DIR" >&2
  exit 1
fi

generate() {
  local key="$1" cert="$2"
  openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
    -keyout "$key" \
    -out "$cert" \
    -subj "/CN=${CN}"
  chmod 600 "$key"
  chmod 644 "$cert"
}

if [ "$(id -u)" -eq 0 ]; then
  # Caso mais simples: root gera direto e já entrega a chave ao nginx.
  generate "$DIR/key.pem" "$DIR/cert.pem"
  chown "$NGINX_UID:$NGINX_GID" "$DIR/key.pem"
else
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  generate "$TMP_DIR/key.pem" "$TMP_DIR/cert.pem"

  if command -v docker >/dev/null 2>&1; then
    # O Docker roda como root no host (sem userns-remap), então consegue gravar
    # em nginx/certs mesmo quando a pasta pertence a root. Também é aqui que
    # ajustamos o dono da chave para o uid do appuser do nginx.
    if ! docker run --rm -u 0 \
      -v "$DIR:/dest" \
      -v "$TMP_DIR:/src:ro" \
      --entrypoint sh "$INSTALL_IMAGE" \
      -c "cp /src/cert.pem /dest/cert.pem && \
          cp /src/key.pem /dest/key.pem && \
          chown ${NGINX_UID}:${NGINX_GID} /dest/key.pem && \
          chmod 600 /dest/key.pem && \
          chmod 644 /dest/cert.pem"; then
      echo "ERRO: falha ao instalar os certificados via Docker em $DIR." >&2
      echo "      Verifique se o Docker está rodando ou rode com sudo: sudo ./scripts/generate-certs.sh ${CN}" >&2
      exit 1
    fi
  else
    # Sem Docker não há como gravar em uma pasta root-owned nem alterar o dono
    # da chave sem privilégio. Falha com instrução clara em vez de gerar uma
    # chave que o nginx não-root não conseguirá ler.
    echo "ERRO: Docker não encontrado e o script não está rodando como root." >&2
    echo "      Rode com sudo: sudo ./scripts/generate-certs.sh ${CN}" >&2
    exit 1
  fi
fi

echo "✅ Self-signed TLS certs generated in $DIR"
echo "   CN=${CN}  expires=365 days  key owner=${NGINX_UID}:${NGINX_GID}"
