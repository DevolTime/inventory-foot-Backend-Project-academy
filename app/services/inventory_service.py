from datetime import datetime, timezone

from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession

from app.config.database import client, database
from app.core.exceptions import (
    IngredientInactiveError,
    InsufficientStockError,
    InvalidBatchError,
    InvalidMovementError,
    InvalidObjectIdError,
    NotFoundError,
)
from app.models.batch import Batch, BatchAllocation
from app.models.inventory_movement import InventoryMovement, MovementType
from app.schemas.inventory_movement_schema import InventoryMovementCreate
from app.services.batch_service import fefo_key, naive

COLLECTION_NAME = "inventory_movements"


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _delta(data: InventoryMovementCreate) -> int:
    """El tipo de movimiento decide si la cantidad entra o sale."""
    if data.movement_type in (MovementType.PURCHASE, MovementType.RETURN):
        return data.quantity
    if data.movement_type in (MovementType.SALE, MovementType.WASTE):
        return -data.quantity
    return data.quantity if data.direction == "in" else -data.quantity


async def _fefo_batches(
    ingredient_oid: ObjectId,
    session: AsyncClientSession | None = None,
    exclude_expired: bool = False,
) -> list[dict]:
    """Lotes con stock, ordenados: primero los que vencen antes."""
    cursor = database["batches"].find(
        {
            "ingredient_id": str(ingredient_oid),
            "quantity": {"$gt": 0},
        },
        session=session,
    )
    batches = [doc async for doc in cursor]
    if exclude_expired:
        today = datetime.now(timezone.utc).date()
        batches = [
            batch for batch in batches
            if batch.get("expiration_date") is None
            or naive(batch["expiration_date"]).date() >= today
        ]
    batches.sort(key=fefo_key)
    return batches


async def register_movement(
    data: InventoryMovementCreate,
    session: AsyncClientSession | None = None,
    user_id: str | None = None,
) -> dict:
    """Único escritor de stock. Si no recibe sesión, abre su transacción."""
    if session is None:
        session = client.start_session()
        async with session:
            async with await session.start_transaction():
                return await _register_movement(data, session, user_id)
    return await _register_movement(data, session, user_id)


async def _register_movement(
    data: InventoryMovementCreate,
    session: AsyncClientSession,
    user_id: str | None,
) -> dict:
    now = datetime.now(timezone.utc)
    ingredient_oid = _object_id(data.ingredient_id)
    ingredient_id = str(ingredient_oid)
    ingredient = await database["ingredients"].find_one(
        {"_id": ingredient_oid},
        session=session,
    )

    if ingredient is None:
        raise NotFoundError("Ingrediente no encontrado")
    if not ingredient.get("active", True):
        raise IngredientInactiveError("No se puede mover un ingrediente inactivo")
    if data.unit_base != ingredient["unit"]:
        raise InvalidMovementError(
            f"El ingrediente usa {ingredient['unit']}, no {data.unit_base}"
        )

    delta = _delta(data)
    balance_after = ingredient["quantity"] + delta
    if balance_after < 0:
        raise InsufficientStockError(
            f"Hay {ingredient['quantity']} {ingredient['unit']} disponibles"
        )

    batch_plan: list[dict] = []
    allocations: list[BatchAllocation] = []
    batch_id = data.batch_id

    if delta > 0:
        if data.batch_id:
            batch = await database["batches"].find_one(
                {
                    "_id": _object_id(data.batch_id),
                    "ingredient_id": ingredient_id,
                },
                session=session,
            )
            if batch is None:
                raise InvalidBatchError(
                    f"Lote no encontrado para este ingrediente: {data.batch_id}"
                )
            batch_plan.append({"_id": batch["_id"], "delta": delta})
        else:
            if data.expiration_date and naive(data.expiration_date) < naive(now):
                raise InvalidBatchError(
                    "La fecha de vencimiento no puede estar en el pasado"
                )
            new_oid = ObjectId()
            batch_id = str(new_oid)
            source = data.source_document or {}
            batch = Batch(
                ingredient_id=ingredient_id,
                code=f"LOT-{now:%Y%m%d}-{str(new_oid)[-6:]}",
                quantity=delta,
                unit_base=data.unit_base,
                expiration_date=data.expiration_date,
                purchase_id=(
                    source["id"] if source.get("type") == "purchase" else None
                ),
                source_document=source or None,
                created_at=now,
                updated_at=now,
            )
            batch_plan.append({"insert": {"_id": new_oid, **batch.model_dump()}})
        allocations.append(BatchAllocation(batch_id=batch_id, quantity=delta))
    else:
        exclude_expired = data.movement_type == MovementType.SALE
        batches = await _fefo_batches(
            ingredient_oid, session, exclude_expired
        )
        available = sum(batch["quantity"] for batch in batches)
        if available < data.quantity:
            lot_label = "lotes vigentes" if exclude_expired else "lotes disponibles"
            raise InsufficientStockError(
                f"Solo hay {available} {data.unit_base} en {lot_label}"
            )
        remaining = data.quantity
        batch_id = None
        for batch in batches:
            if remaining <= 0:
                break
            take = min(remaining, batch["quantity"])
            allocations.append(
                BatchAllocation(batch_id=str(batch["_id"]), quantity=take)
            )
            batch_plan.append({"_id": batch["_id"], "delta": -take})
            remaining -= take

    movement = InventoryMovement(
        ingredient_id=ingredient_id,
        batch_id=batch_id,
        movement_type=data.movement_type,
        quantity=delta,
        unit_base=data.unit_base,
        balance_after=balance_after,
        created_at=now,
        user_id=user_id,
        source_document=data.source_document,
        notes=data.notes,
        allocations=allocations,
    )

    # Movimiento, lotes y stock: todo dentro de la misma transacción.
    result = await database[COLLECTION_NAME].insert_one(
        movement.model_dump(),
        session=session,
    )

    for action in batch_plan:
        if "insert" in action:
            await database["batches"].insert_one(
                action["insert"],
                session=session,
            )
        else:
            await database["batches"].update_one(
                {"_id": action["_id"]},
                {
                    "$inc": {"quantity": action["delta"]},
                    "$set": {"updated_at": now},
                },
                session=session,
            )

    await database["ingredients"].update_one(
        {"_id": ingredient_oid},
        {
            "$set": {
                "quantity": balance_after,
                "updated_at": now,
            }
        },
        session=session,
    )
    return {
        "id": str(result.inserted_id),
        **movement.model_dump(mode="json"),
    }


async def get_movements(
    ingredient_id: str | None = None,
    movement_type: MovementType | None = None,
    limit: int = 100,
    user_id: str | None = None,
) -> list[dict]:
    query: dict = {}
    if ingredient_id:
        query["ingredient_id"] = str(_object_id(ingredient_id))
    if movement_type:
        query["movement_type"] = movement_type.value
    if user_id:
        query["user_id"] = user_id

    cursor = (
        database[COLLECTION_NAME]
        .find(query)
        .sort("created_at", -1)
        .limit(limit)
    )
    movements = []
    async for document in cursor:
        document["id"] = str(document.pop("_id"))
        movements.append(document)
    return movements


def _serialize_ingredient(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def get_out_of_stock() -> list[dict]:
    """Ingredientes activos con existencia cero."""
    cursor = database["ingredients"].find(
        {"active": True, "quantity": 0}
    )
    return [_serialize_ingredient(doc) async for doc in cursor]


async def get_low_stock() -> list[dict]:
    """Activos con stock > 0 pero menor o igual a minimum_stock."""
    query = {
        "active": True,
        "quantity": {"$gt": 0},
        "$expr": {"$lte": ["$quantity", "$minimum_stock"]},
    }
    cursor = database["ingredients"].find(query)
    return [_serialize_ingredient(doc) async for doc in cursor]
