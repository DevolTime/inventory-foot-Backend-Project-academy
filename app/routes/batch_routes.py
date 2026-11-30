from fastapi import APIRouter, Depends

from app.schemas.batch_schema import BatchResponse
from app.services.batch_service import get_batches
from app.services.auth_service import get_current_user

router = APIRouter(
    prefix="/api/batches",
    tags=["Batches"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/", response_model=list[BatchResponse])
async def list_batches(ingredient_id: str | None = None):
    return await get_batches(ingredient_id)
