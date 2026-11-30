from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import Depends
from pymongo.errors import DuplicateKeyError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config.database import database
from app.core.exceptions import (
    ForbiddenError,
    InvalidCredentialsError,
    InvalidObjectIdError,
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


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID de usuario no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    document.pop("password_hash", None)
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
    Role.ADMIN, Role.STAFF, Role.CAJERO, Role.MESERO
)
# Quién puede consultar ventas y reportes.
get_current_reporter = require_roles(Role.ADMIN, Role.STAFF, Role.CAJERO)


async def list_users(
    skip: int = 0,
    limit: int = 100,
    active_only: bool = False,
) -> list[dict]:
    query = {"active": True} if active_only else {}
    cursor = (
        database["users"]
        .find(query)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    return [_serialize(document) async for document in cursor]


async def get_user_by_id(user_id: str) -> dict | None:
    document = await database["users"].find_one({"_id": _object_id(user_id)})
    return _serialize(document) if document else None


async def _ensure_admin_available(
    current: dict,
    role: str | None = None,
    active: bool | None = None,
) -> None:
    """Evita que el último administrador activo pierda su rol o se desactive."""
    loses_admin = current.get("role") == "admin" and (
        (role is not None and role != "admin") or active is False
    )
    if not loses_admin or not current.get("active", True):
        return

    other_admins = await database["users"].count_documents(
        {
            "role": "admin",
            "active": True,
            "_id": {"$ne": current["_id"]},
        }
    )
    if other_admins == 0:
        raise ForbiddenError("Debe quedar al menos un administrador activo")


async def set_user_active(
    user_id: str,
    active: bool,
    actor_id: str,
) -> dict | None:
    oid = _object_id(user_id)
    current = await database["users"].find_one({"_id": oid})
    if current is None:
        return None

    if not active and str(current["_id"]) == actor_id:
        raise ForbiddenError("No puedes desactivar tu propio usuario")
    await _ensure_admin_available(current, active=active)

    await database["users"].update_one(
        {"_id": oid},
        {
            "$set": {
                "active": active,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return await get_user_by_id(user_id)


async def change_user_password(user_id: str, new_password: str) -> dict | None:
    oid = _object_id(user_id)
    current = await database["users"].find_one({"_id": oid})
    if current is None:
        return None

    await database["users"].update_one(
        {"_id": oid},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    # Las sesiones antiguas dejan de ser válidas al cambiar la contraseña.
    closed = await database["sessions"].delete_many({"user_id": user_id})
    return {
        "message": "Contraseña actualizada correctamente",
        "sessions_closed": closed.deleted_count,
    }


async def change_user_role(user_id: str, role: Role) -> dict | None:
    oid = _object_id(user_id)
    current = await database["users"].find_one({"_id": oid})
    if current is None:
        return None

    value = role.value if isinstance(role, Role) else str(role)
    await _ensure_admin_available(current, role=value)
    await database["users"].update_one(
        {"_id": oid},
        {
            "$set": {
                "role": value,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return await get_user_by_id(user_id)
