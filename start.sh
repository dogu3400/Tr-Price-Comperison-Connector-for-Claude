#!/usr/bin/env bash
# Starts the connector on any host. Installs dependencies with the SAME Python
# that runs the server, so it works even if the host picked the wrong runtime.
set -e
cd "$(dirname "$0")"
PY="$(command -v python3 || command -v python)"
VER="$("$PY" -c 'import sys; print("%d%d" % sys.version_info[:2])')"
DEPS="$PWD/.deps-py$VER"
export PYTHONPATH="$DEPS${PYTHONPATH:+:$PYTHONPATH}"

if ! "$PY" -c "import mcp, httpx, bs4, lxml" 2>/dev/null; then
  echo "[start.sh] Installing dependencies for Python $VER into $DEPS ..."
  "$PY" -m pip --version >/dev/null 2>&1 || "$PY" -m ensurepip --user >/dev/null 2>&1 || true
  "$PY" -m pip install --quiet --upgrade --target "$DEPS" -r requirements.txt
fi

exec "$PY" server.py --http --port "${PORT:-8000}"
