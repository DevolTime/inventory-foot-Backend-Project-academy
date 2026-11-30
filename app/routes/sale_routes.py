from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.sale_schema import SaleCreate, SaleResponse
from app.services.auth_service import (
    get_current_reporter,
    get_current_seller,
    get_current_user,
)
from app.services.sale_service import create_sale, get_sale_by_id, get_sales

router = APIRouter(
    prefix="/api/sales",
    tags=["Sales"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=SaleResponse, status_code=201)
async def create_new_sale(
    data: SaleCreate,
    user: dict = Depends(get_current_seller),
):
    return await create_sale(data, user["id"])


@router.get("/", response_model=list[SaleResponse])
async def list_sales(
    recipe_id: str | None = None,
    user_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    skip: int = Query(default=0, ge=0),
    start_date: date | None = None,
    end_date: date | None = None,
    _reporter: dict = Depends(get_current_reporter),
):
    return await get_sales(
        recipe_id, user_id, limit, skip, start_date, end_date
    )


@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(
    sale_id: str,
    _reporter: dict = Depends(get_current_reporter),
):
    sale = await get_sale_by_id(sale_id)
    if sale is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    return sale
