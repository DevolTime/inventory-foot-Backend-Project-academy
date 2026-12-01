#!/usr/bin/env bash
# Arranca la API de FastAPI usando el entorno virtual del proyecto.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -x "venv/bin/python" ]; then
  echo "No existe venv/bin/python." >&2
  echo "Crea el entorno con: python3 -m venv venv" >&2
  echo "Luego instala dependencias: source venv/bin/activate && pip install -r requirements.txt" >&2
  exit 1
fi

if [ ! -f ".env" ]; then
  echo "No existe el archivo .env." >&2
  echo "Créalo con: cp .env.example .env" >&2
  exit 1
fi

HOST="${API_HOST:-127.0.0.1}"
PORT="${API_PORT:-8000}"

echo "Arrancando API en http://$HOST:$PORT"
echo "Documentación: http://$HOST:$PORT/docs"
echo "Health check:  http://$HOST:$PORT/api/health"
echo

exec "venv/bin/python" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload
