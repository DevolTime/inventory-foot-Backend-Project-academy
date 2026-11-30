from datetime import datetime, timezone

from bson import ObjectId

from app.config.database import database
from app.core.exceptions import (
    InvalidObjectIdError,
    NoChangesError,
    NotFoundError,
)
from app.models.supplier import Supplier
from app.schemas.supplier_schema import SupplierCreate, SupplierUpdate


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


async def create_supplier(data: SupplierCreate) -> dict:
    supplier = Supplier(**data.model_dump())
    result = await database["suppliers"].insert_one(supplier.model_dump())
    return _serialize({**supplier.model_dump(), "_id": result.inserted_id})


async def get_suppliers(active_only: bool = True) -> list[dict]:
    query = {"active": True} if active_only else {}
    cursor = database["suppliers"].find(query).sort("name", 1)
    return [_serialize(doc) async for doc in cursor]


async def get_supplier_by_id(supplier_id: str) -> dict | None:
    document = await database["suppliers"].find_one(
        {"_id": _object_id(supplier_id)}
    )
    return _serialize(document) if document else None


async def update_supplier(supplier_id: str, data: SupplierUpdate) -> dict | None:
    oid = _object_id(supplier_id)
    current = await database["suppliers"].find_one({"_id": oid})
    if current is None:
        return None
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise NoChangesError("No se enviaron campos para actualizar")
    changes["updated_at"] = datetime.now(timezone.utc)
    await database["suppliers"].update_one({"_id": oid}, {"$set": changes})
    return await get_supplier_by_id(supplier_id)


async def deactivate_supplier(supplier_id: str) -> dict | None:
    result = await database["suppliers"].update_one(
        {"_id": _object_id(supplier_id)},
        {
            "$set": {
                "active": False,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    if result.matched_count == 0:
        return None
    return await get_supplier_by_id(supplier_id)
