from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.models.batch import BatchAllocation


class SaleItem(BaseModel):
    """Consumo real de un ingrediente en una venta."""

    ingredient_id: str
    ingredient_name: str
    quantity: int = Field(gt=0, description="Total en unidad base")
    unit_base: str
    allocations: list[BatchAllocation] = Field(default_factory=list)


class Sale(BaseModel):
    recipe_id: str
    recipe_name: str
    quantity: int = Field(gt=0, description="Número de platos")
    unit_price: float = Field(gt=0)
    total_price: float = Field(gt=0)
    items: list[SaleItem]
    status: Literal["completed"] = "completed"
    user_id: str | None = None
    sold_at: datetime
    notes: str | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
