from fastapi import APIRouter, Depends, Query

from app.models.inventory_movement import MovementType
from app.schemas.inventory_movement_schema import (
    InventoryMovementCreate,
    InventoryMovementResponse,
)
from app.services.inventory_service import get_movements, register_movement
from app.services.auth_service import get_current_manager, get_current_user

router = APIRouter(
    prefix="/api/inventory-movements",
    tags=["Inventory movements"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=InventoryMovementResponse, status_code=201)
async def create_movement(
    data: InventoryMovementCreate,
    user: dict = Depends(get_current_manager),
):
    return await register_movement(data, user_id=user["id"])


@router.get("/", response_model=list[InventoryMovementResponse])
async def list_movements(
    ingredient_id: str | None = None,
    movement_type: MovementType | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    user_id: str | None = None,
):
    return await get_movements(ingredient_id, movement_type, limit, user_id)
