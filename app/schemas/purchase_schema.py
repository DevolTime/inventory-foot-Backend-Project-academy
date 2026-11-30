from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.purchase import PurchaseItem
from app.schemas.ingredient_schema import Unit


class PurchaseItemCreate(BaseModel):
    ingredient_id: str
    quantity: float = Field(gt=0)
    unit: Unit
    unit_cost: float = Field(gt=0, description="Costo por unidad base")
    expiration_date: date | None = None


class PurchaseCreate(BaseModel):
    supplier_id: str
    purchased_at: datetime | None = None
    items: list[PurchaseItemCreate] = Field(min_length=1)
    notes: str | None = None


class PurchaseResponse(BaseModel):
    id: str
    supplier_id: str
    supplier_name: str
    items: list[PurchaseItem]
    total_cost: float
    purchased_at: datetime
    status: str
    user_id: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
