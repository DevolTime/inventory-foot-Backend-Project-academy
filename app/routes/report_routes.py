from datetime import date

from fastapi import APIRouter, Depends, Query

from app.schemas.report_schema import (
    ExpiringBatch,
    SalesSummary,
    TopRecipe,
)
from app.services.auth_service import get_current_reporter
from app.services.report_service import (
    get_expiring_batches,
    get_sales_summary,
    get_top_recipes,
)

router = APIRouter(
    prefix="/api/reports",
    tags=["Reports"],
    dependencies=[Depends(get_current_reporter)],
)


@router.get("/sales-summary", response_model=SalesSummary)
async def sales_summary(
    start_date: date | None = None,
    end_date: date | None = None,
):
    return await get_sales_summary(start_date, end_date)


@router.get("/top-recipes", response_model=list[TopRecipe])
async def top_recipes(
    limit: int = Query(default=5, ge=1, le=50),
    start_date: date | None = None,
    end_date: date | None = None,
):
    return await get_top_recipes(limit, start_date, end_date)


@router.get("/expiring-batches", response_model=list[ExpiringBatch])
async def expiring_batches(
    days: int = Query(default=7, ge=0, le=365),
):
    return await get_expiring_batches(days)
