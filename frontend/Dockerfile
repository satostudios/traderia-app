# Stage 1: Build do frontend
FROM node:22-alpine AS builder

WORKDIR /app

# Copiar package.json e package-lock.json primeiro (cache)
COPY package*.json ./

# Instalar dependências
# Usamos npm install ao invés de npm ci para maior resiliência
RUN npm install

# Copiar resto do código
# Depende do frontend/.dockerignore: sem ele, o node_modules local
# sobrescreve o instalado acima e o build quebra.
COPY . .

# Build para produção
RUN npm run build

# Stage 2: Imagem final com nginx
# Usando versão 1.31.0 que contém a correção para CVE-2026-42945
# Versões vulneráveis: 0.6.27 até 1.30.0
# Versões corrigidas: 1.30.1 ou 1.31.0+
FROM nginx:1.31.0-alpine

RUN addgroup -g 1001 -S appgroup && adduser -u 1001 -S appuser -G appgroup

# Copiar arquivos buildados do builder para o diretório padrão do nginx
COPY --from=builder /app/dist /usr/share/nginx/html

# Ajustar permissões para o user não-root
RUN chown -R appuser:appgroup /usr/share/nginx/html && \
    chown -R appuser:appgroup /var/cache/nginx && \
    chown -R appuser:appgroup /var/log/nginx && \
    touch /var/run/nginx.pid && \
    chown appuser:appgroup /var/run/nginx.pid && \
    sed -i 's/listen 80;/listen 8080;/' /etc/nginx/conf.d/default.conf

EXPOSE 8080

USER appuser

CMD ["nginx", "-g", "daemon off;"]
