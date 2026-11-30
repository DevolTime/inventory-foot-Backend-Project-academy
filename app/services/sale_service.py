from datetime import date, datetime, timezone

from bson import ObjectId

from app.config.database import client, database
from app.core.date_range import date_range_query
from app.core.exceptions import (
    IngredientInactiveError,
    InsufficientStockError,
    InvalidObjectIdError,
    InvalidRecipeError,
    NotFoundError,
    RecipeInactiveError,
)
from app.models.inventory_movement import MovementType
from app.models.sale import Sale, SaleItem
from app.schemas.inventory_movement_schema import InventoryMovementCreate
from app.schemas.sale_schema import SaleCreate
from app.services.inventory_service import register_movement


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def create_sale(data: SaleCreate, user_id: str | None = None) -> dict:
    recipe_oid = _object_id(data.recipe_id)
    recipe = await database["recipes"].find_one({"_id": recipe_oid})
    if recipe is None:
        raise NotFoundError("Receta no encontrada")
    if not recipe.get("active", True):
        raise RecipeInactiveError("La receta está inactiva")

    now = datetime.now(timezone.utc)
    sale_oid = ObjectId()
    plan: list[dict] = []

    # Validación legible antes de escribir. register_movement vuelve a
    # comprobar todo dentro de la transacción por si cambia el stock.
    for item in recipe["ingredients"]:
        ingredient_id = item["ingredient_id"]
        ingredient = await database["ingredients"].find_one(
            {"_id": _object_id(ingredient_id)}
        )
        if ingredient is None:
            raise NotFoundError(
                f"Ingrediente no encontrado: {ingredient_id}"
            )
        if not ingredient.get("active", True):
            raise IngredientInactiveError(
                f"El ingrediente {ingredient['name']} está inactivo"
            )
        if item["unit_base"] != ingredient["unit"]:
            raise InvalidRecipeError(
                f"La receta ya no coincide con el ingrediente {ingredient['name']}"
            )

        needed = item["quantity_base"] * data.quantity
        if needed <= 0:
            raise InvalidRecipeError("Cantidad de receta no válida")
        if ingredient["quantity"] < needed:
            raise InsufficientStockError(
                f"Hay {ingredient['quantity']} {ingredient['unit']} "
                f"disponibles de {ingredient['name']}"
            )

        plan.append({
            "ingredient_id": ingredient_id,
            "ingredient_name": ingredient["name"],
            "quantity": needed,
            "unit_base": ingredient["unit"],
        })

    total_price = round(recipe["price"] * data.quantity, 2)

    # Venta + movimientos + lotes + stock: una sola transacción.
    session = client.start_session()
    async with session:
        async with await session.start_transaction():
            sale_items = []
            for item in plan:
                movement = await register_movement(
                    user_id=user_id,
                    data=InventoryMovementCreate(
                        ingredient_id=item["ingredient_id"],
                        movement_type=MovementType.SALE,
                        quantity=item["quantity"],
                        unit_base=item["unit_base"],
                        source_document={
                            "type": "sale",
                            "id": str(sale_oid),
                        },
                        notes=(
                            f"Venta de {data.quantity} plato(s): "
                            f"{recipe['name']}"
                        ),
                    ),
                    session=session,
                )
                sale_items.append(
                    SaleItem(
                        ingredient_id=item["ingredient_id"],
                        ingredient_name=item["ingredient_name"],
                        quantity=item["quantity"],
                        unit_base=item["unit_base"],
                        allocations=movement["allocations"],
                    ).model_dump()
                )

            sale = Sale(
                recipe_id=str(recipe_oid),
                recipe_name=recipe["name"],
                quantity=data.quantity,
                unit_price=recipe["price"],
                total_price=total_price,
                items=[SaleItem(**item) for item in sale_items],
                user_id=user_id,
                sold_at=now,
                notes=data.notes,
                created_at=now,
                updated_at=now,
            )
            await database["sales"].insert_one(
                {"_id": sale_oid, **sale.model_dump()},
                session=session,
            )

    return await get_sale_by_id(str(sale_oid))


async def get_sale_by_id(sale_id: str) -> dict | None:
    document = await database["sales"].find_one(
        {"_id": _object_id(sale_id)}
    )
    return _serialize(document) if document else None


async def get_sales(
    recipe_id: str | None = None,
    user_id: str | None = None,
    limit: int = 100,
    skip: int = 0,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict]:
    query = date_range_query(start_date, end_date)
    if recipe_id:
        query["recipe_id"] = str(_object_id(recipe_id))
    if user_id:
        query["user_id"] = user_id
    cursor = (
        database["sales"]
        .find(query)
        .sort("sold_at", -1)
        .skip(skip)
        .limit(limit)
    )
    return [_serialize(doc) async for doc in cursor]
