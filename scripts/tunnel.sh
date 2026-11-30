#!/usr/bin/env bash
# Túnel público do Traderia via Cloudflare Quick Tunnel (gratuito, sem conta).
#
# Por que em container: alguns firewalls e VPNs bloqueiam o host de falar com a
# sub-rede Docker. O cloudflared rodando DENTRO da rede traderia_network fala
# com https://nginx:443 sem passar por esse bloqueio.
#
# A URL gerada é aleatória e muda a cada restart do container. Quando o
# Cloudflare responde 429 (ou o registro antigo dá "Tunnel not found"), o
# container é descartado e a espera da próxima tentativa cresce 60s.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

CONTAINER="traderia_cloudflared"
COMPOSE=(docker compose --profile tunnel)

# Espera por tentativa: 60s, 120s, 180s, 240s (4 tentativas). As variáveis
# podem ser sobrescritas em testes; em produção os valores padrão valem.
INITIAL_WAIT="${INITIAL_WAIT:-60}"
WAIT_STEP="${WAIT_STEP:-60}"
MAX_ATTEMPTS="${MAX_ATTEMPTS:-4}"

url_from_logs() {
  docker logs "$CONTAINER" 2>&1 \
    | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' \
    | tail -n 1 || true
}

rate_limited() {
  local matches
  matches="$(docker logs "$CONTAINER" 2>&1 \
    | grep -E 'provisioning failed with status 429|Tunnelstore request failed|Unauthorized: Tunnel not found' \
    || true)"
  [ -n "$matches" ]
}

wait_for_url() {
  local wait="$INITIAL_WAIT" attempt=1 next url deadline reason

  while [ "$attempt" -le "$MAX_ATTEMPTS" ]; do
    printf 'Aguardando a URL do túnel (tentativa %d/%d, até %ds)' \
      "$attempt" "$MAX_ATTEMPTS" "$wait"
    deadline=$(( $(date +%s) + wait ))
    while [ "$(date +%s)" -lt "$deadline" ]; do
      url="$(url_from_logs)"
      if [ -n "$url" ]; then
        echo
        echo "Túnel ativo: $url"
        return 0
      fi
      printf '.'
      sleep 2
    done
    echo

    if rate_limited; then
      reason="429 do Cloudflare ou registro de túnel antigo"
    else
      reason="URL não apareceu nos logs"
    fi
    echo "Tentativa $attempt sem URL ($reason)." >&2

    if [ "$attempt" -lt "$MAX_ATTEMPTS" ]; then
      next=$(( wait + WAIT_STEP ))
      echo "Descartando o container; próxima tentativa esperará até ${next}s." >&2
      "${COMPOSE[@]}" rm -f cloudflared >/dev/null
      "${COMPOSE[@]}" up -d cloudflared
      wait="$next"
      attempt=$(( attempt + 1 ))
    else
      break
    fi
  done

  echo "A URL não apareceu após $MAX_ATTEMPTS tentativas." >&2
  echo "Aguarde alguns minutos antes de tentar de novo para não agravar o 429." >&2
  echo "Veja os logs:" >&2
  echo "  docker logs -f $CONTAINER" >&2
  return 1
}

case "${1:-up}" in
  up)
    "${COMPOSE[@]}" up -d cloudflared
    wait_for_url
    ;;
  renew)
    # Sequência confiável: parar, remover o registro/logs antigos e criar outro.
    "${COMPOSE[@]}" stop cloudflared || true
    "${COMPOSE[@]}" rm -f cloudflared >/dev/null
    "${COMPOSE[@]}" up -d cloudflared
    wait_for_url
    ;;
  url)
    url="$(url_from_logs)"
    if [ -z "$url" ]; then
      echo "Túnel não está ativo. Rode: ./scripts/tunnel.sh up" >&2
      echo "Para gerar uma URL nova: ./scripts/tunnel.sh renew" >&2
      exit 1
    fi
    echo "$url"
    ;;
  logs)
    docker logs -f "$CONTAINER"
    ;;
  down|stop)
    "${COMPOSE[@]}" stop cloudflared
    echo "Túnel parado (o app continua local)."
    ;;
  *)
    echo "Uso: $0 {up|renew|url|logs|down}" >&2
    exit 2
    ;;
esac
