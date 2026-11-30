from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class PurchaseItem(BaseModel):
    ingredient_id: str
    ingredient_name: str
    quantity: float          # cantidad original solicitada
    unit: str                # unidad original (kg, g, l, ml, unit)
    quantity_base: int       # convertida a g / ml / unit
    unit_base: str
    unit_cost: float         # costo por unidad base
    line_total: float
    expiration_date: datetime | None = None


class Purchase(BaseModel):
    supplier_id: str
    supplier_name: str
    items: list[PurchaseItem]
    total_cost: float
    purchased_at: datetime
    status: Literal["pending", "completed"] = "pending"
    user_id: str | None = None
    notes: str | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
