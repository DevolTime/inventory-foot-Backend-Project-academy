from fastapi import APIRouter

from app.schemas.batch_schema import BatchResponse
from app.services.batch_service import get_batches

router = APIRouter(prefix="/api/batches", tags=["Batches"])


@router.get("/", response_model=list[BatchResponse])
async def list_batches(ingredient_id: str | None = None):
    return await get_batches(ingredient_id)
