#!/usr/bin/env bash
# macOS and Linux: sets up on the first run, then starts the app.
set -e
cd "$(dirname "$0")/backend"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python -m playwright install chromium
fi
[ -f .env ] || cp .env.example .env
echo "Internship agent: http://localhost:8787"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8787 --log-level warning
