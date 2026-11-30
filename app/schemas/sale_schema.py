from datetime import datetime

from pydantic import BaseModel, Field

from app.models.sale import SaleItem


class SaleCreate(BaseModel):
    recipe_id: str
    quantity: int = Field(gt=0, description="Número de platos vendidos")
    notes: str | None = None


class SaleResponse(BaseModel):
    id: str
    recipe_id: str
    recipe_name: str
    quantity: int
    unit_price: float
    total_price: float
    items: list[SaleItem]
    status: str
    user_id: str | None = None
    sold_at: datetime
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
