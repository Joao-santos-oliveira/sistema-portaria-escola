#!/usr/bin/env bash
set -euo pipefail

# Script de Backup Diário do PostgreSQL 16 (Portaria CES Sarom)
# Instalado via cron às 02:00 BRT pelo setup_hetzner.sh

BACKUP_DIR="${BACKUP_DIR:-/var/backups/portaria-sarom}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
ENV_FILE="${ENV_FILE:-/opt/sistema-portaria-escola/.env}"

mkdir -p "$BACKUP_DIR"

if [ -f "$ENV_FILE" ]; then
    # shellcheck disable=SC1090
    source <(grep -E '^(POSTGRES_USER|POSTGRES_DB)=' "$ENV_FILE")
fi

PG_USER="${POSTGRES_USER:-sarom}"
PG_DB="${POSTGRES_DB:-portaria_sarom}"
STAMP="$(date +%Y-%m-%d_%H-%M-%S)"
TARGET_FILE="${BACKUP_DIR}/portaria_sarom_${STAMP}.sql.gz"

docker exec sarom-portaria-db pg_dump -U "$PG_USER" "$PG_DB" | gzip -9 > "$TARGET_FILE"

# Remover backups locais com mais de 30 dias
find "$BACKUP_DIR" -type f -name "portaria_sarom_*.sql.gz" -mtime +"$RETENTION_DAYS" -delete

echo "[backup] Concluído com sucesso: $TARGET_FILE"
