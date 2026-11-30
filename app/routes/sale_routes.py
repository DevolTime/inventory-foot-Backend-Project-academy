from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.sale_schema import SaleCreate, SaleResponse
from app.services.auth_service import get_current_user
from app.services.sale_service import create_sale, get_sale_by_id, get_sales

router = APIRouter(
    prefix="/api/sales",
    tags=["Sales"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=SaleResponse, status_code=201)
async def create_new_sale(
    data: SaleCreate,
    user: dict = Depends(get_current_user),
):
    return await create_sale(data, user["id"])


@router.get("/", response_model=list[SaleResponse])
async def list_sales(
    recipe_id: str | None = None,
    user_id: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    return await get_sales(recipe_id, user_id, limit)


@router.get("/{sale_id}", response_model=SaleResponse)
async def get_sale(sale_id: str):
    sale = await get_sale_by_id(sale_id)
    if sale is None:
        raise HTTPException(status_code=404, detail="Venta no encontrada")
    return sale
