#!/usr/bin/env bash
# Local dev server. Builds the sample book on first run, then serves on :8000.
# Real book: run the private build.py first, then BOOK_DIR=dist/web ./dev.sh
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}

if [ ! -f dist/web/index.html ]; then
  echo "no dist/web yet: generating the sample book"
  "$PY" tools/make_dev_book.py dist/web dist/web/fingerprints.npz
fi

if [ -f .env ]; then set -a; . ./.env; set +a; fi
export SECRET_KEY=${SECRET_KEY:-$("$PY" -c 'import secrets;print(secrets.token_hex(32))')}
export ADMIN_EMAIL=${ADMIN_EMAIL:-admin@example.com}
if [ -z "${ADMIN_PASSWORD:-}" ]; then
  ADMIN_PASSWORD=$("$PY" -c 'import secrets;print(secrets.token_urlsafe(9))')
  echo "dev admin: $ADMIN_EMAIL / $ADMIN_PASSWORD  (change on first sign-in)"
fi
export ADMIN_PASSWORD
export BOOK_DIR=${BOOK_DIR:-$PWD/dist/web}
export FINGERPRINTS=${FINGERPRINTS:-$BOOK_DIR/fingerprints.npz}
export DATA_DIR=${DATA_DIR:-$PWD/data}
# Secure-only cookies are dropped over plain http, so local dev needs this off.
export COOKIE_SECURE=${COOKIE_SECURE:-0}

exec "$PY" -m flask --app app:create_app run --host 127.0.0.1 --port "${PORT:-8000}"
