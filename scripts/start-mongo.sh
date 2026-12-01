#!/usr/bin/env bash
# Arranca MongoDB como replica set de un nodo (requerido por las transacciones).
set -euo pipefail

DATA_DIR="${MONGO_DATA_DIR:-$HOME/mongodb-data}"
PORT="${MONGO_PORT:-27017}"
REPL_SET="${MONGO_REPL_SET:-rs0}"

if ! command -v mongod >/dev/null 2>&1; then
  echo "No se encontró el comando 'mongod'." >&2
  echo "Instala MongoDB Community Server y vuelve a intentarlo." >&2
  exit 1
fi

mkdir -p "$DATA_DIR"

echo "Arrancando MongoDB como replica set '$REPL_SET'"
echo "  Datos:  $DATA_DIR"
echo "  Puerto: $PORT"
echo
echo "En otra terminal ejecuta esto SOLO la primera vez:"
echo "  mongosh --eval 'rs.initiate()'"
echo
echo "Para comprobar que quedó bien:"
echo "  mongosh --eval 'rs.status().ok'   # debe imprimir 1"
echo

exec mongod --replSet "$REPL_SET" --dbpath "$DATA_DIR" --bind_ip 127.0.0.1 --port "$PORT"
