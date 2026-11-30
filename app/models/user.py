from datetime import datetime, timezone

from pydantic import BaseModel, Field


class User(BaseModel):
    username: str
    email: str | None = None
    password_hash: str
    role: str = "staff"
    active: bool = True
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
