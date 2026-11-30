from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import Depends
from pymongo.errors import DuplicateKeyError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.database import database
from app.core.exceptions import (
    ForbiddenError,
    InvalidCredentialsError,
    UnauthorizedError,
    UserAlreadyExistsError,
)
from app.core.security import (
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User
from app.schemas.user_schema import Role, UserCreate

SESSION_HOURS = 24
bearer_scheme = HTTPBearer(auto_error=False)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def register_user(data: UserCreate) -> dict:
    """Crea un usuario. Solo lo llama el endpoint con token de admin."""
    query = {"username": data.username}
    if data.email:
        query = {
            "$or": [
                {"username": data.username},
                {"email": data.email},
            ]
        }
    if await database["users"].find_one(query):
        raise UserAlreadyExistsError("El usuario o email ya existe")

    user = User(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role.value,
    )
    try:
        result = await database["users"].insert_one(user.model_dump())
    except DuplicateKeyError:
        raise UserAlreadyExistsError("El usuario o email ya existe")
    document = await database["users"].find_one({"_id": result.inserted_id})
    return _serialize(document)


async def authenticate(username: str, password: str) -> dict:
    """Verifica credenciales y abre una sesión con token opaco."""
    user = await database["users"].find_one({"username": username})
    if (
        user is None
        or not user.get("active", True)
        or not verify_password(password, user["password_hash"])
    ):
        raise InvalidCredentialsError("Usuario o contraseña incorrectos")

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=SESSION_HOURS)
    token = generate_token()
    await database["sessions"].insert_one(
        {
            "token_hash": hash_token(token),
            "user_id": str(user["_id"]),
            "created_at": now,
            "expires_at": expires_at,
        }
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": SESSION_HOURS * 3600,
    }


async def logout_user(
    credentials: HTTPAuthorizationCredentials | None,
) -> dict:
    """Cierra la sesión borrando el token de la base de datos."""
    if credentials is None:
        raise UnauthorizedError("Se requiere un token Bearer")
    await database["sessions"].delete_one(
        {"token_hash": hash_token(credentials.credentials)}
    )
    return {"message": "Sesión cerrada correctamente"}


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Dependencia que exige un token válido en todas las rutas protegidas."""
    if credentials is None:
        raise UnauthorizedError("Se requiere un token Bearer")

    session = await database["sessions"].find_one(
        {
            "token_hash": hash_token(credentials.credentials),
            "expires_at": {"$gt": datetime.now(timezone.utc)},
        }
    )
    if session is None:
        raise UnauthorizedError("Token inválido o expirado")

    try:
        user_oid = ObjectId(session["user_id"])
    except Exception:
        raise UnauthorizedError("Token inválido o expirado")

    user = await database["users"].find_one(
        {"_id": user_oid, "active": True}
    )
    if user is None:
        raise UnauthorizedError("Token inválido o expirado")
    return _serialize(user)


async def get_current_admin(user: dict = Depends(get_current_user)) -> dict:
    """Dependencia que además exige el rol admin."""
    if user.get("role") != "admin":
        raise ForbiddenError("Se requiere rol de administrador")
    return user


def require_roles(*allowed: Role):
    """Crea una dependencia que solo permite los roles indicados."""
    names = {role.value for role in allowed}

    async def dependency(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in names:
            raise ForbiddenError(
                "No tienes permiso para esta acción. "
                f"Roles permitidos: {', '.join(sorted(names))}"
            )
        return user

    return dependency


# Dueños del catálogo y de las entradas de stock.
get_current_manager = require_roles(Role.ADMIN, Role.STAFF)
# Quién puede registrar ventas.
get_current_seller = require_roles(
    Role.ADMIN, Role.STAFF, Role.CASHIER, Role.WAITER
)
# Quién puede consultar ventas y reportes.
get_current_reporter = require_roles(Role.ADMIN, Role.STAFF, Role.CASHIER)
