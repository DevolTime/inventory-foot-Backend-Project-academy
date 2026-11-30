from datetime import date, datetime

from bson import ObjectId

from app.config.database import database
from app.core.exceptions import InvalidObjectIdError


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def naive(value: datetime | date) -> datetime:
    """Unifica fechas con/sin zona (y fechas simples) para poder comparar."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    return datetime.combine(value, datetime.min.time())


def fefo_key(batch: dict):
    expiration = batch.get("expiration_date")
    return (
        expiration is None,
        naive(expiration) if expiration else datetime.max,
        naive(batch["created_at"]),
    )


async def get_batches(
    ingredient_id: str | None = None,
    include_empty: bool = False,
) -> list[dict]:
    query: dict = {}
    if ingredient_id:
        query["ingredient_id"] = str(_object_id(ingredient_id))
    if not include_empty:
        query["quantity"] = {"$gt": 0}

    cursor = database["batches"].find(query)
    batches = [doc async for doc in cursor]
    batches.sort(key=fefo_key)

    for batch in batches:
        batch["id"] = str(batch.pop("_id"))
    return batches
