from fastapi import APIRouter, Depends, Query

from app.schemas.inventory_movement_schema import InventoryMovementResponse
from app.schemas.waste_schema import WasteCreate, WasteReason
from app.services.waste_service import create_waste, get_wastes
from app.services.auth_service import get_current_user

router = APIRouter(
    prefix="/api/waste",
    tags=["Waste"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=InventoryMovementResponse, status_code=201)
async def create_new_waste(data: WasteCreate):
    return await create_waste(data)


@router.get("/", response_model=list[InventoryMovementResponse])
async def list_wastes(
    ingredient_id: str | None = None,
    reason: WasteReason | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    return await get_wastes(ingredient_id, reason, limit)
