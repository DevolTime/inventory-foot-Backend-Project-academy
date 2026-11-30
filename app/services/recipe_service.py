from datetime import datetime, timezone

from bson import ObjectId

from app.config.database import database
from app.core.exceptions import (
    IngredientInactiveError,
    InvalidObjectIdError,
    InvalidRecipeError,
    NoChangesError,
    NotFoundError,
)
from app.core.units import (
    convert_to_base,
    ensure_same_dimension,
    get_base_unit,
)
from app.models.recipe import Recipe, RecipeIngredient
from app.schemas.recipe_schema import RecipeCreate, RecipeIngredientCreate


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def _validate_ingredients(
    items: list[RecipeIngredientCreate],
) -> list[dict]:
    """Valida la receta contra ingredientes reales y convierte a unidad base."""
    seen: set[str] = set()
    validated: list[dict] = []

    for item in items:
        if item.ingredient_id in seen:
            raise InvalidRecipeError(
                f"Ingrediente duplicado en la receta: {item.ingredient_id}"
            )
        seen.add(item.ingredient_id)

        ingredient = await database["ingredients"].find_one(
            {"_id": _object_id(item.ingredient_id)}
        )
        if ingredient is None:
            raise NotFoundError(
                f"Ingrediente no encontrado: {item.ingredient_id}"
            )
        if not ingredient.get("active", True):
            raise IngredientInactiveError(
                f"El ingrediente {ingredient['name']} está inactivo"
            )

        ensure_same_dimension(item.unit.value, ingredient["unit"])
        quantity_base = convert_to_base(item.quantity, item.unit.value)
        if quantity_base <= 0:
            raise InvalidRecipeError(
                "La cantidad por plato es demasiado pequeña"
            )

        unit_base = get_base_unit(item.unit.value)
        if unit_base != ingredient["unit"]:
            raise InvalidRecipeError(
                f"La receta usa {unit_base}, pero el ingrediente usa "
                f"{ingredient['unit']}"
            )

        validated.append({
            "ingredient_id": item.ingredient_id,
            "ingredient_name": ingredient["name"],
            "quantity": item.quantity,
            "unit": item.unit.value,
            "quantity_base": quantity_base,
            "unit_base": unit_base,
        })

    return validated


async def create_recipe(data: RecipeCreate) -> dict:
    validated = await _validate_ingredients(data.ingredients)
    recipe = Recipe(
        name=data.name,
        price=data.price,
        ingredients=[RecipeIngredient(**item) for item in validated],
    )
    result = await database["recipes"].insert_one(recipe.model_dump())
    return await get_recipe_by_id(str(result.inserted_id))


async def get_recipe_by_id(recipe_id: str) -> dict | None:
    document = await database["recipes"].find_one(
        {"_id": _object_id(recipe_id)}
    )
    return _serialize(document) if document else None


async def get_recipes(active_only: bool = True) -> list[dict]:
    query = {"active": True} if active_only else {}
    cursor = database["recipes"].find(query).sort("name", 1)
    return [_serialize(doc) async for doc in cursor]


async def update_recipe(recipe_id: str, data: RecipeUpdate) -> dict | None:
    oid = _object_id(recipe_id)
    current = await database["recipes"].find_one({"_id": oid})
    if current is None:
        return None

    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "price", "ingredients"):
        if changes.get(field) is None:
            changes.pop(field, None)

    if not changes:
        raise NoChangesError("No se enviaron campos para actualizar")

    if "ingredients" in changes:
        validated = await _validate_ingredients(data.ingredients)
        changes["ingredients"] = [
            RecipeIngredient(**item).model_dump() for item in validated
        ]

    changes["updated_at"] = datetime.now(timezone.utc)
    await database["recipes"].update_one({"_id": oid}, {"$set": changes})
    return await get_recipe_by_id(recipe_id)


async def deactivate_recipe(recipe_id: str) -> dict | None:
    result = await database["recipes"].update_one(
        {"_id": _object_id(recipe_id)},
        {
            "$set": {
                "active": False,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count == 0:
        return None
    return await get_recipe_by_id(recipe_id)


async def set_recipe_active(recipe_id: str, active: bool) -> dict | None:
    result = await database["recipes"].update_one(
        {"_id": _object_id(recipe_id)},
        {
            "$set": {
                "active": active,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count == 0:
        return None
    return await get_recipe_by_id(recipe_id)
