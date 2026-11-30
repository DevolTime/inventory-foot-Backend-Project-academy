from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class WasteReason(str, Enum):
    EXPIRED = "expired"
    DAMAGED = "damaged"
    PREPARATION = "preparation"
    OTHER = "other"


class WasteCreate(BaseModel):
    ingredient_id: str
    quantity: int = Field(gt=0, description="Cantidad positiva en unidad base")
    unit_base: Literal["g", "ml", "unit"]
    reason: WasteReason
    batch_id: str | None = None
    notes: str | None = None
