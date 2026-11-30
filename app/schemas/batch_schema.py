from datetime import datetime

from pydantic import BaseModel


class BatchResponse(BaseModel):
    id: str
    ingredient_id: str
    code: str
    quantity: int
    unit_base: str
    expiration_date: datetime | None = None
    purchase_id: str | None = None
    created_at: datetime
    updated_at: datetime
