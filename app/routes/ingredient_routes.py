from fastapi import APIRouter, Depends, HTTPException
from app.schemas.ingredient_schema import (
    IngredientCreate,
    IngredientUpdate
)

from app.services.ingredient_service import (
    create_ingredient,
    get_all_ingredients,
    get_ingredient_by_id,
    update_ingredient,
    deactivate_ingredient
)
from app.services.auth_service import get_current_manager, get_current_user

router = APIRouter(
    prefix="/api/ingredients",
    tags=["Ingredients"],
    dependencies=[Depends(get_current_user)],
)

@router.post("/")
async def create_new_ingredient(
    data: IngredientCreate,
    user: dict = Depends(get_current_manager),
):
    return await create_ingredient(data, user["id"])

@router.get("/")
async def list_ingredients():
    return await get_all_ingredients()

@router.get("/{ingredient_id}")
async def get_ingredient(ingredient_id: str):
    ingredient = await get_ingredient_by_id(ingredient_id)
    if ingredient is None:
        raise HTTPException(
            status_code=404,
            detail="Ingrediente no encontrado"
        )
    return ingredient

@router.put("/{ingredient_id}")
async def update_existing_ingredient(
    ingredient_id: str,
    data: IngredientUpdate,
    user: dict = Depends(get_current_manager),
):
    ingredient = await update_ingredient(ingredient_id, data, user["id"])
    if ingredient is None:
        raise HTTPException(
            status_code=404,
            detail="Ingrediente no encontrado o sin cambios"
        )
    return ingredient


@router.delete("/{ingredient_id}")
async def delete_ingredient(
    ingredient_id: str,
    _manager: dict = Depends(get_current_manager),
):
    ingredient = await deactivate_ingredient(ingredient_id)
    if ingredient is None:
        raise HTTPException(
            status_code=404,
            detail="Ingrediente no encontrado"
        )
    return {
        "message": "Ingrediente desactivado correctamente",
        "ingredient": ingredient
    }