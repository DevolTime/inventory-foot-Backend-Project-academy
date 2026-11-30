from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.purchase_schema import PurchaseCreate, PurchaseResponse
from app.services.purchase_service import (
    create_purchase,
    get_purchase_by_id,
    get_purchases,
)
from app.services.auth_service import get_current_manager, get_current_user

router = APIRouter(
    prefix="/api/purchases",
    tags=["Purchases"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=PurchaseResponse, status_code=201)
async def create_new_purchase(
    data: PurchaseCreate,
    user: dict = Depends(get_current_manager),
):
    return await create_purchase(data, user["id"])


@router.get("/", response_model=list[PurchaseResponse])
async def list_purchases(
    supplier_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    return await get_purchases(supplier_id, limit)


@router.get("/{purchase_id}", response_model=PurchaseResponse)
async def get_purchase(purchase_id: str):
    purchase = await get_purchase_by_id(purchase_id)
    if purchase is None:
        raise HTTPException(status_code=404, detail="Compra no encontrada")
    return purchase
