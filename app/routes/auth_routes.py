from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from app.schemas.user_schema import (
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserResponse,
)
from app.services.auth_service import (
    authenticate,
    bearer_scheme,
    get_current_admin,
    get_current_user,
    logout_user,
    register_user,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/register", response_model=UserResponse, status_code=201)
async def register(
    data: UserCreate,
    admin: dict = Depends(get_current_admin),
):
    return await register_user(data)


@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest):
    return await authenticate(data.username, data.password)


@router.post("/logout")
async def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
):
    return await logout_user(credentials)


@router.get("/me", response_model=UserResponse)
async def me(user: dict = Depends(get_current_user)):
    return user
