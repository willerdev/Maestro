#!/bin/sh
# Start the full Maestro desk API on Render.
# Render Postgres URLs use postgres:// or postgresql://; SQLAlchemy here needs psycopg.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ -z "${DATABASE_URL:-}" ]; then
  echo "DATABASE_URL is required" >&2
  exit 1
fi

case "$DATABASE_URL" in
  postgres://*)
    DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgres://}"
    ;;
  postgresql://*)
    DATABASE_URL="postgresql+psycopg://${DATABASE_URL#postgresql://}"
    ;;
esac

case "$DATABASE_URL" in
  *sslmode=*) ;;
  *.render.com*|*.neon.tech*)
    case "$DATABASE_URL" in
      *\?*) DATABASE_URL="${DATABASE_URL}&sslmode=require" ;;
      *) DATABASE_URL="${DATABASE_URL}?sslmode=require" ;;
    esac
    ;;
esac
export DATABASE_URL

if [ -z "${JWT_SECRET:-}" ] || [ "$JWT_SECRET" = "change-me" ] || [ "$JWT_SECRET" = "replace-with-a-long-random-string" ]; then
  echo "Set JWT_SECRET to a long random value" >&2
  exit 1
fi

if [ -z "${MASTER_KEY:-}" ]; then
  echo "MASTER_KEY is required and must be base64 for 32 bytes" >&2
  exit 1
fi

export PYTHONPATH="${PYTHONPATH:-backend:risk-engine:shared/python}"
export PORT="${PORT:-8000}"

cd "$ROOT/database"
python -m alembic upgrade head
cd "$ROOT"

exec python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port "$PORT" --proxy-headers --forwarded-allow-ips="*"
