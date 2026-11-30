from bson import ObjectId

from app.config.database import database
from app.core.exceptions import InvalidObjectIdError
from app.models.inventory_movement import MovementType
from app.schemas.inventory_movement_schema import InventoryMovementCreate
from app.schemas.waste_schema import WasteCreate, WasteReason
from app.services.inventory_service import register_movement

COLLECTION_NAME = "inventory_movements"


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def create_waste(data: WasteCreate, user_id: str | None = None) -> dict:
    """Registra una merma usando el único escritor de stock."""
    ingredient_id = str(_object_id(data.ingredient_id))
    return await register_movement(
        user_id=user_id,
        data=InventoryMovementCreate(
            ingredient_id=ingredient_id,
            movement_type=MovementType.WASTE,
            quantity=data.quantity,
            unit_base=data.unit_base,
            batch_id=data.batch_id,
            source_document={
                "type": "waste",
                "reason": data.reason.value,
            },
            notes=data.notes,
        )
    )


async def get_wastes(
    ingredient_id: str | None = None,
    reason: WasteReason | None = None,
    limit: int = 100,
    user_id: str | None = None,
) -> list[dict]:
    query: dict = {"movement_type": MovementType.WASTE.value}
    if ingredient_id:
        query["ingredient_id"] = str(_object_id(ingredient_id))
    if reason:
        query["source_document.reason"] = reason.value
    if user_id:
        query["user_id"] = user_id

    cursor = (
        database[COLLECTION_NAME]
        .find(query)
        .sort("created_at", -1)
        .limit(limit)
    )
    return [_serialize(document) async for document in cursor]
