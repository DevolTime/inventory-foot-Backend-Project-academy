from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.user_schema import (
    UserActiveUpdate,
    UserPasswordUpdate,
    UserResponse,
    UserRoleUpdate,
)
from app.services.auth_service import (
    change_user_password,
    change_user_role,
    get_current_admin,
    get_user_by_id,
    list_users,
    set_user_active,
)

router = APIRouter(
    prefix="/api/users",
    tags=["Users"],
    dependencies=[Depends(get_current_admin)],
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Usuario no encontrado")


@router.get("/", response_model=list[UserResponse])
async def list_all_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    active_only: bool = False,
):
    return await list_users(skip=skip, limit=limit, active_only=active_only)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(user_id: str):
    user = await get_user_by_id(user_id)
    if user is None:
        raise _not_found()
    return user


@router.patch("/{user_id}/active", response_model=UserResponse)
async def update_user_active(
    user_id: str,
    data: UserActiveUpdate,
    admin: dict = Depends(get_current_admin),
):
    user = await set_user_active(user_id, data.active, admin["id"])
    if user is None:
        raise _not_found()
    return user


@router.patch("/{user_id}/password")
async def update_user_password(
    user_id: str,
    data: UserPasswordUpdate,
):
    result = await change_user_password(user_id, data.new_password)
    if result is None:
        raise _not_found()
    return result


@router.patch("/{user_id}/role", response_model=UserResponse)
async def update_user_role(
    user_id: str,
    data: UserRoleUpdate,
):
    user = await change_user_role(user_id, data.role)
    if user is None:
        raise _not_found()
    return user
