"""Mensaje claro cuando MongoDB no está configurado como replica set."""

import asyncio
import json
import sys
from pathlib import Path

from pymongo.errors import OperationFailure

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database_errors import (  # noqa: E402
    REPLICA_SET_DETAIL,
    is_replica_set_transaction_error,
)
from app.main import mongo_operation_error_handler  # noqa: E402

results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


standalone = OperationFailure(
    "Transaction numbers are only allowed on a replica set member or mongos",
    code=20,
)
unsupported = OperationFailure(
    "This MongoDB deployment does not support transactions",
    code=20,
)
duplicate = OperationFailure(
    "E11000 duplicate key error collection: restaurante.users",
    code=11000,
)

check(
    "Detecta transacción sin replica set",
    is_replica_set_transaction_error(standalone),
)
check(
    "Detecta despliegue sin soporte de transacciones",
    is_replica_set_transaction_error(unsupported),
)
check(
    "No confunde otros errores de MongoDB",
    not is_replica_set_transaction_error(duplicate),
)

response = asyncio.run(mongo_operation_error_handler(None, standalone))
payload = json.loads(response.body)
check("Responde 503 ante falta de replica set", response.status_code == 503)
check(
    "Incluye instrucciones para corregirlo",
    payload.get("detail") == REPLICA_SET_DETAIL
    and "replica set" in payload["detail"]
    and "rs.initiate" in payload["detail"],
    payload.get("detail"),
)

other = asyncio.run(mongo_operation_error_handler(None, duplicate))
check(
    "Otros errores de MongoDB siguen siendo 500",
    other.status_code == 500,
)

passed = sum(1 for state in results if state == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
