from datetime import datetime, timezone

from bson import ObjectId

from app.config.database import client, database
from app.core.exceptions import InvalidObjectIdError, NoChangesError
from app.core.units import convert_to_base, ensure_same_dimension, get_base_unit
from app.models.ingredient import Ingredient
from app.models.inventory_movement import MovementType
from app.schemas.ingredient_schema import IngredientCreate, IngredientUpdate
from app.schemas.inventory_movement_schema import InventoryMovementCreate
from app.services.inventory_service import register_movement


def _object_id(ingredient_id: str) -> ObjectId:
    if not ObjectId.is_valid(ingredient_id):
        raise InvalidObjectIdError(
            f"ID de ingrediente no válido: {ingredient_id}"
        )
    return ObjectId(ingredient_id)


def _unit_value(unit) -> str:
    return getattr(unit, "value", unit)


async def create_ingredient(data: IngredientCreate, user_id: str | None = None):
    base_unit = get_base_unit(data.unit.value)
    ingredient = Ingredient(
        name=data.name,
        category=data.category,
        quantity=0,  # se carga con el movimiento inicial
        unit=base_unit,
        minimum_stock=data.minimum_stock,
    )
    initial_quantity = convert_to_base(data.quantity, data.unit.value)
    final_quantity = 0
    updated_at = ingredient.updated_at

    # Ingrediente + movimiento inicial + lote: una sola transacción.
    session = client.start_session()
    async with session:
        async with await session.start_transaction():
            result = await database["ingredients"].insert_one(
                ingredient.model_dump(), session=session
            )
            ingredient_id = str(result.inserted_id)

            if initial_quantity > 0:
                movement = await register_movement(
                    user_id=user_id,
                    data=InventoryMovementCreate(
                        ingredient_id=ingredient_id,
                        movement_type=MovementType.ADJUSTMENT,
                        quantity=initial_quantity,
                        unit_base=base_unit,
                        direction="in",
                        source_document={
                            "type": "ingredient_creation",
                            "id": ingredient_id,
                        },
                        notes="Stock inicial del ingrediente",
                    ),
                    session=session,
                )
                final_quantity = movement["balance_after"]
                updated_at = movement["created_at"]

    return {
        "id": ingredient_id,
        **ingredient.model_dump(mode="json"),
        "quantity": final_quantity,
        "updated_at": updated_at,
    }


async def get_all_ingredients():
    cursor = database["ingredients"].find({"active": True})
    ingredients = []
    async for document in cursor:
        document["id"] = str(document.pop("_id"))
        ingredients.append(document)
    return ingredients


async def get_ingredient_by_id(ingredient_id: str):
    document = await database["ingredients"].find_one(
        {"_id": _object_id(ingredient_id)}
    )
    if document is None:
        return None
    document["id"] = str(document.pop("_id"))
    return document


async def update_ingredient(
    ingredient_id: str,
    data: IngredientUpdate,
    user_id: str | None = None,
):
    oid = _object_id(ingredient_id)
    update_data = data.model_dump(exclude_unset=True)
    if not update_data:
        raise NoChangesError("No se enviaron campos para actualizar")

    session = client.start_session()
    async with session:
        async with await session.start_transaction():
            current = await database["ingredients"].find_one(
                {"_id": oid}, session=session
            )
            if current is None:
                return None

            if "quantity" in update_data or "unit" in update_data:
                new_quantity = update_data.get("quantity")
                new_unit = update_data.get("unit")
                current_base = current["unit"]

                if new_quantity is not None:
                    requested_unit = (
                        _unit_value(new_unit) if new_unit is not None else current_base
                    )
                    ensure_same_dimension(requested_unit, current_base)
                    target = convert_to_base(new_quantity, requested_unit)
                    delta = target - current["quantity"]

                    if delta != 0:
                        await register_movement(
                            user_id=user_id,
                            data=InventoryMovementCreate(
                                ingredient_id=ingredient_id,
                                movement_type=MovementType.ADJUSTMENT,
                                quantity=abs(delta),
                                unit_base=current_base,
                                direction="in" if delta > 0 else "out",
                                source_document={
                                    "type": "ingredient_update",
                                    "id": ingredient_id,
                                },
                                notes="Ajuste desde edición de ingrediente",
                            ),
                            session=session,
                        )

                    update_data["unit"] = get_base_unit(requested_unit)
                else:
                    ensure_same_dimension(_unit_value(new_unit), current_base)
                    update_data["unit"] = current_base

            # quantity ya fue aplicada por register_movement; no se vuelve a escribir
            update_data.pop("quantity", None)
            update_data["updated_at"] = datetime.now(timezone.utc)
            await database["ingredients"].update_one(
                {"_id": oid},
                {"$set": update_data},
                session=session,
            )

    return await get_ingredient_by_id(ingredient_id)


async def deactivate_ingredient(ingredient_id: str):
    result = await database["ingredients"].update_one(
        {"_id": _object_id(ingredient_id)},
        {
            "$set": {
                "active": False,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count == 0:
        return None
    return await get_ingredient_by_id(ingredient_id)
