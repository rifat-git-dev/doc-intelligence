#!/bin/sh
# Starts the API (private, 127.0.0.1:8000) and the web app (public, :7860) in one Space container.
set -eu

# Fail closed: a public URL must never serve the app without a password.
if [ -z "${APP_USERNAME:-}" ] || [ -z "${APP_PASSWORD:-}" ]; then
  echo "APP_USERNAME and APP_PASSWORD must be set as Space secrets. Refusing to start without a password." >&2
  exit 1
fi

# Key between the web app and the API. Generated on every start and never leaves the container.
INTERNAL_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"

DATA_DIR="$HOME/data"
mkdir -p "$DATA_DIR/uploads"

cd "$HOME/app/backend"
API_KEYS="$INTERNAL_KEY" \
ENVIRONMENT=production \
DATABASE_URL="sqlite:///$DATA_DIR/docintel.db" \
STORAGE_DIR="$DATA_DIR/uploads" \
QUEUE_BACKEND=thread \
CORS_ORIGINS="" \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

cd "$HOME/app/web"
BACKEND_URL="http://127.0.0.1:8000" \
BACKEND_API_KEY="$INTERNAL_KEY" \
PORT=7860 \
HOSTNAME=0.0.0.0 \
  node server.js &
WEB_PID=$!

# If either process stops, stop the container so the platform restarts it.
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null; do
  sleep 5
done
echo "A process exited; stopping the container." >&2
kill "$API_PID" "$WEB_PID" 2>/dev/null || true
exit 1
