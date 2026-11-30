from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.recipe_schema import (
    RecipeActiveUpdate,
    RecipeCreate,
    RecipeResponse,
    RecipeUpdate,
)
from app.services.auth_service import (
    get_current_admin,
    get_current_manager,
    get_current_user,
)
from app.services.recipe_service import (
    create_recipe,
    deactivate_recipe,
    get_recipe_by_id,
    get_recipes,
    set_recipe_active,
    update_recipe,
)

router = APIRouter(
    prefix="/api/recipes",
    tags=["Recipes"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=RecipeResponse, status_code=201)
async def create_new_recipe(
    data: RecipeCreate,
    _manager: dict = Depends(get_current_manager),
):
    return await create_recipe(data)


@router.get("/", response_model=list[RecipeResponse])
async def list_recipes(active_only: bool = Query(default=True)):
    return await get_recipes(active_only)


@router.get("/{recipe_id}", response_model=RecipeResponse)
async def get_recipe(recipe_id: str):
    recipe = await get_recipe_by_id(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    return recipe


@router.put("/{recipe_id}", response_model=RecipeResponse)
async def update_existing_recipe(
    recipe_id: str,
    data: RecipeUpdate,
    _manager: dict = Depends(get_current_manager),
):
    recipe = await update_recipe(recipe_id, data)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    return recipe


@router.delete("/{recipe_id}")
async def delete_recipe(
    recipe_id: str,
    _admin: dict = Depends(get_current_admin),
):
    recipe = await deactivate_recipe(recipe_id)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    return {
        "message": "Receta desactivada correctamente",
        "recipe": recipe,
    }


@router.patch("/{recipe_id}/active", response_model=RecipeResponse)
async def update_recipe_active(
    recipe_id: str,
    data: RecipeActiveUpdate,
    _admin: dict = Depends(get_current_admin),
):
    recipe = await set_recipe_active(recipe_id, data.active)
    if recipe is None:
        raise HTTPException(status_code=404, detail="Receta no encontrada")
    return recipe
