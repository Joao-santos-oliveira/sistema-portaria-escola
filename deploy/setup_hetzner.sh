#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Provisionamento Automatizado na Hetzner Cloud (Ubuntu 24.04 LTS)
# Uso na VPS: sudo ./deploy/setup_hetzner.sh portaria.cooperativaeducacionalsarom.com
# ==============================================================================

DOMAIN="${1:-}"
if [ -z "$DOMAIN" ]; then
    echo "Uso: sudo $0 <dominio-ou-subdominio>"
    echo "Exemplo: sudo $0 portaria.cooperativaeducacionalsarom.com"
    exit 1
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

echo "==> [1/6] Ajustando timezone para America/Sao_Paulo e pacotes base..."
timedatectl set-timezone America/Sao_Paulo
apt-get update -y
apt-get install -y curl ca-certificates gnupg ufw debian-keyring debian-archive-keyring apt-transport-https openssl

echo "==> [2/6] Instalando Docker Engine & Docker Compose (se necessário)..."
if ! command -v docker >/dev/null 2>&1; then
    curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

echo "==> [3/6] Instalando Caddy Server (HTTPS Let's Encrypt automático)..."
if ! command -v caddy >/dev/null 2>&1; then
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -y && apt-get install -y caddy
fi

echo "==> [4/6] Configurando Firewall UFW (SSH, HTTP 80, HTTPS 443)..."
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "==> [5/6] Gerando arquivo .env de produção (se ainda não existir)..."
if [ ! -f "$APP_DIR/.env" ]; then
    GEN_SECRET="$(openssl rand -hex 32)"
    GEN_PG_PASS="$(openssl rand -hex 18)"
    GEN_ADMIN_PASS="Ces@$(openssl rand -hex 6)!"
    GEN_DEV_TOKEN="ces-prod-portaria-$(openssl rand -hex 18)"
    GEN_SALAS_TOKEN="ces-prod-salas-$(openssl rand -hex 18)"

    cp "$APP_DIR/.env.example" "$APP_DIR/.env"
    sed -i "s|^APP_ENV=.*|APP_ENV=production|" "$APP_DIR/.env"
    sed -i "s|^SECRET_KEY=.*|SECRET_KEY=${GEN_SECRET}|" "$APP_DIR/.env"
    sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${GEN_PG_PASS}|" "$APP_DIR/.env"
    sed -i "s|^DEFAULT_ADMIN_PASSWORD=.*|DEFAULT_ADMIN_PASSWORD=${GEN_ADMIN_PASS}|" "$APP_DIR/.env"
    sed -i "s|^DEFAULT_DEVICE_TOKEN=.*|DEFAULT_DEVICE_TOKEN=${GEN_DEV_TOKEN}|" "$APP_DIR/.env"
    sed -i "s|^DEFAULT_CLASSROOM_DEVICE_TOKEN=.*|DEFAULT_CLASSROOM_DEVICE_TOKEN=${GEN_SALAS_TOKEN}|" "$APP_DIR/.env"
    sed -i "s|^VITE_API_BASE_URL=.*|VITE_API_BASE_URL=|" "$APP_DIR/.env"
    chmod 600 "$APP_DIR/.env"

    echo "----------------------------------------------------------------------"
    echo "CREDENCIAIS DE PRODUÇÃO GERADAS (salvas em $APP_DIR/.env):"
    echo "  Painel URL:                 https://${DOMAIN}"
    echo "  Admin E-mail:               (definido em DEFAULT_ADMIN_EMAIL no .env)"
    echo "  Admin Senha Inicial:        ${GEN_ADMIN_PASS}"
    echo "  X-Device-Token (Portaria):  ${GEN_DEV_TOKEN}"
    echo "  X-Device-Token (14 Salas):  ${GEN_SALAS_TOKEN}"
    echo "  Webhook Hikvision Portaria: https://${DOMAIN}/hikvision/events"
    echo "  Endpoint 14 Salas USB HID:  https://${DOMAIN}/api/v1/salas/leitura"
    echo "----------------------------------------------------------------------"
fi

echo "==> [6/6] Subindo containers de produção, configurando HTTPS Caddy e Cron de Backup..."
docker compose -f "$APP_DIR/docker-compose.prod.yml" up -d --build

sed "s|{\$PORTARIA_DOMAIN:portaria.cooperativaeducacionalsarom.com}|${DOMAIN}|g" "$APP_DIR/deploy/Caddyfile" > /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy

chmod +x "$APP_DIR/deploy/backup_db.sh"
CRON_JOB="0 2 * * * ENV_FILE=${APP_DIR}/.env ${APP_DIR}/deploy/backup_db.sh >> /var/log/portaria-backup.log 2>&1"
(crontab -l 2>/dev/null | grep -v "backup_db.sh" || true; echo "$CRON_JOB") | crontab -

echo ""
echo "Deploy concluído! Sistema ativo em: https://${DOMAIN}"
