"""Traducción de errores de MongoDB a mensajes entendibles."""

from pymongo.errors import OperationFailure

REPLICA_SET_DETAIL = (
    "MongoDB no está configurado como replica set. "
    "Inicia mongod con --replSet rs0 y ejecuta "
    'mongosh --eval "rs.initiate()". '
    "Consulta el README, sección Linux / bash."
)


def is_replica_set_transaction_error(exc: OperationFailure) -> bool:
    """Detecta el error típico de MongoDB cuando corre sin replica set."""
    message = str(exc).lower()
    return (
        "transaction numbers are only allowed" in message
        or "does not support transactions" in message
        or ("transaction" in message and "replica set" in message)
    )
