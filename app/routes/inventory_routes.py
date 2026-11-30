from fastapi import APIRouter, Depends, Query

from app.services.inventory_service import (
    get_low_stock,
    get_movements,
    get_out_of_stock,
)
from app.services.auth_service import get_current_user

router = APIRouter(
    prefix="/api/inventory",
    tags=["Inventory"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/out-of-stock")
async def out_of_stock():
    return await get_out_of_stock()


@router.get("/low-stock")
async def low_stock():
    return await get_low_stock()


@router.get("/{ingredient_id}/movements")
async def ingredient_movements(
    ingredient_id: str,
    limit: int = Query(default=100, ge=1, le=500),
):
    return await get_movements(ingredient_id=ingredient_id, limit=limit)
