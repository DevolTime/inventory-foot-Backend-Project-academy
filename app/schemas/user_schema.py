from datetime import datetime
from enum import Enum

from pydantic import BaseModel, EmailStr, Field


class Role(str, Enum):
    ADMIN = "admin"
    STAFF = "staff"
    CAJERO = "cajero"
    MESERO = "mesero"


class UserCreate(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[A-Za-z0-9_.-]+$",
        description="Usuario permitido: letras, números, punto, guion y guion bajo",
    )
    email: EmailStr | None = None
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.STAFF


class UserPasswordUpdate(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


class UserRoleUpdate(BaseModel):
    role: Role


class UserActiveUpdate(BaseModel):
    active: bool


class LoginRequest(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: str
    username: str
    email: str | None = None
    role: str
    active: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
