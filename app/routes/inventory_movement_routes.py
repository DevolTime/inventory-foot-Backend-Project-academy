from fastapi import APIRouter, Query

from app.models.inventory_movement import MovementType
from app.schemas.inventory_movement_schema import (
    InventoryMovementCreate,
    InventoryMovementResponse,
)
from app.services.inventory_service import get_movements, register_movement

router = APIRouter(
    prefix="/api/inventory-movements",
    tags=["Inventory movements"],
)


@router.post("/", response_model=InventoryMovementResponse, status_code=201)
async def create_movement(data: InventoryMovementCreate):
    return await register_movement(data)


@router.get("/", response_model=list[InventoryMovementResponse])
async def list_movements(
    ingredient_id: str | None = None,
    movement_type: MovementType | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    return await get_movements(ingredient_id, movement_type, limit)
