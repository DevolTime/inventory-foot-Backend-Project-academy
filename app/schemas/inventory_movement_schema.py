from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.batch import BatchAllocation
from app.models.inventory_movement import MovementType


class InventoryMovementCreate(BaseModel):
    ingredient_id: str = Field(
        min_length=24, max_length=24,
        description="ObjectId del ingrediente como texto",
    )
    movement_type: MovementType
    quantity: int = Field(gt=0, description="Cantidad positiva en unidad base")
    unit_base: Literal["g", "ml", "unit"]
    direction: Literal["in", "out"] = "in"  # solo aplica a adjustment
    batch_id: str | None = None
    expiration_date: date | None = None  # solo aplica a entradas
    user_id: str | None = None
    source_document: dict | None = None
    notes: str | None = None


class InventoryMovementResponse(BaseModel):
    id: str
    ingredient_id: str
    batch_id: str | None = None
    movement_type: MovementType
    quantity: int
    unit_base: str
    balance_after: int
    created_at: datetime
    user_id: str | None = None
    source_document: dict | None = None
    notes: str | None = None
    allocations: list[BatchAllocation] = Field(default_factory=list)
