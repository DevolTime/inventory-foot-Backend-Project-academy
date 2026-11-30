
from datetime import datetime, timezone
from pydantic import BaseModel, Field


class Ingredient(BaseModel):
    name: str
    category: str
    quantity: int = Field(ge=0)
    unit: str
    minimum_stock: int = Field(default=0, ge=0)
    active: bool = True
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
