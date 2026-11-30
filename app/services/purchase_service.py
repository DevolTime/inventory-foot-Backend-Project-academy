from datetime import date, datetime, time, timezone

from bson import ObjectId

from app.config.database import client, database
from app.core.exceptions import (
    IngredientInactiveError,
    InvalidBatchError,
    InvalidObjectIdError,
    InvalidPurchaseError,
    NotFoundError,
    SupplierInactiveError,
)
from app.core.units import convert_to_base, ensure_same_dimension
from app.models.inventory_movement import MovementType
from app.models.purchase import Purchase, PurchaseItem
from app.schemas.inventory_movement_schema import InventoryMovementCreate
from app.schemas.purchase_schema import PurchaseCreate
from app.services.inventory_service import register_movement


def _object_id(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise InvalidObjectIdError(f"ID no válido: {value}")
    return ObjectId(value)


def _serialize(document: dict) -> dict:
    document["id"] = str(document.pop("_id"))
    return document


def _to_datetime(value: date | None) -> datetime | None:
    """Pydantic usa date; MongoDB necesita datetime."""
    if value is None:
        return None
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


async def create_purchase(data: PurchaseCreate, user_id: str | None = None) -> dict:
    supplier_oid = _object_id(data.supplier_id)
    supplier = await database["suppliers"].find_one({"_id": supplier_oid})
    if supplier is None:
        raise NotFoundError("Proveedor no encontrado")
    if not supplier.get("active", True):
        raise SupplierInactiveError("El proveedor está inactivo")

    now = datetime.now(timezone.utc)

    # Validación completa ANTES de escribir nada.
    seen: set[str] = set()
    validated: list[dict] = []
    for item in data.items:
        if item.ingredient_id in seen:
            raise InvalidPurchaseError(
                f"Ingrediente duplicado en la compra: {item.ingredient_id}"
            )
        seen.add(item.ingredient_id)

        if item.expiration_date and item.expiration_date < now.date():
            raise InvalidBatchError(
                "La fecha de vencimiento no puede estar en el pasado"
            )

        ingredient = await database["ingredients"].find_one(
            {"_id": _object_id(item.ingredient_id)}
        )
        if ingredient is None:
            raise NotFoundError(
                f"Ingrediente no encontrado: {item.ingredient_id}"
            )
        if not ingredient.get("active", True):
            raise IngredientInactiveError(
                f"El ingrediente {ingredient['name']} está inactivo"
            )
        ensure_same_dimension(item.unit.value, ingredient["unit"])

        quantity_base = convert_to_base(item.quantity, item.unit.value)
        line_total = round(quantity_base * item.unit_cost, 2)
        validated.append({
            "ingredient_id": item.ingredient_id,
            "ingredient_name": ingredient["name"],
            "quantity": item.quantity,
            "unit": item.unit.value,
            "quantity_base": quantity_base,
            "unit_base": ingredient["unit"],
            "unit_cost": item.unit_cost,
            "line_total": line_total,
            "expiration_date": _to_datetime(item.expiration_date),
        })

    purchase_oid = ObjectId()
    purchase = Purchase(
        supplier_id=data.supplier_id,
        supplier_name=supplier["name"],
        items=[PurchaseItem(**item) for item in validated],
        total_cost=round(sum(item["line_total"] for item in validated), 2),
        purchased_at=data.purchased_at or now,
        user_id=user_id,
        notes=data.notes,
        created_at=now,
        updated_at=now,
    )
    # Compra + movimientos + lotes + stock + estado: una sola transacción.
    session = client.start_session()
    async with session:
        async with await session.start_transaction():
            await database["purchases"].insert_one(
                {"_id": purchase_oid, **purchase.model_dump()},
                session=session,
            )

            # Cada ítem usa el único escritor de stock y deja su movimiento.
            for item in validated:
                await register_movement(
                    user_id=user_id,
                    data=InventoryMovementCreate(
                        ingredient_id=item["ingredient_id"],
                        movement_type=MovementType.PURCHASE,
                        quantity=item["quantity_base"],
                        unit_base=item["unit_base"],
                        expiration_date=item["expiration_date"],
                        source_document={
                            "type": "purchase",
                            "id": str(purchase_oid),
                        },
                        notes="Entrada por compra",
                    ),
                    session=session,
                )

            await database["purchases"].update_one(
                {"_id": purchase_oid},
                {
                    "$set": {
                        "status": "completed",
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
                session=session,
            )

    return await get_purchase_by_id(str(purchase_oid))


async def get_purchase_by_id(purchase_id: str) -> dict | None:
    document = await database["purchases"].find_one(
        {"_id": _object_id(purchase_id)}
    )
    return _serialize(document) if document else None


async def get_purchases(
    supplier_id: str | None = None,
    limit: int = 100,
) -> list[dict]:
    query: dict = {}
    if supplier_id:
        query["supplier_id"] = str(_object_id(supplier_id))
    cursor = (
        database["purchases"]
        .find(query)
        .sort("purchased_at", -1)
        .limit(limit)
    )
    return [_serialize(doc) async for doc in cursor]
