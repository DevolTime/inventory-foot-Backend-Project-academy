from datetime import datetime, timezone

from pydantic import BaseModel, Field


class BatchAllocation(BaseModel):
    """Cuánto se tomó de un lote en un movimiento."""

    batch_id: str
    quantity: int


class Batch(BaseModel):
    ingredient_id: str
    code: str
    quantity: int = Field(ge=0)
    unit_base: str
    expiration_date: datetime | None = None
    purchase_id: str | None = None
    source_document: dict | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
