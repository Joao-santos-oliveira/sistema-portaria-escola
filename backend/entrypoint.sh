#!/usr/bin/env sh
set -e

if [ "$1" = "uvicorn" ]; then
    echo "[entrypoint] Running Alembic migrations..."
    alembic upgrade head
fi

exec "$@"
