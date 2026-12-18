#!/bin/sh
set -eu

if [ "${TTYLOG_AUTO_MIGRATE:-1}" = "1" ]; then
  echo "[ttylog] running database migrations..."
  uv run --no-sync alembic upgrade heads
fi

echo "[ttylog] starting uvicorn..."
exec uv run --no-sync uvicorn ttylog.main:build_production_app \
  --factory \
  --host 0.0.0.0 \
  --port 8000 \
  --no-proxy-headers \
  --ws-max-size 1048576
