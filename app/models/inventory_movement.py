from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

from app.models.batch import BatchAllocation


class MovementType(str, Enum):
    PURCHASE = "purchase"
    SALE = "sale"
    WASTE = "waste"
    ADJUSTMENT = "adjustment"
    RETURN = "return"


class InventoryMovement(BaseModel):
    ingredient_id: str
    batch_id: str | None = None
    movement_type: MovementType
    quantity: int  # con signo: + entrada, - salida
    unit_base: str
    balance_after: int
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    user_id: str | None = None
    source_document: dict | None = None
    notes: str | None = None
    allocations: list[BatchAllocation] = Field(default_factory=list)
