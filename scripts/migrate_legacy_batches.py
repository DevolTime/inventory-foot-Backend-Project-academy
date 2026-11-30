"""Migra el stock historico que no tiene lotes.

Uso:
    python scripts/migrate_legacy_batches.py           # simulacion (no escribe)
    python scripts/migrate_legacy_batches.py --apply   # escribe en MongoDB

Solo inserta lotes y, cuando no hay historial, un movimiento adjustment.
No modifica ni borra documentos existentes. Es idempotente: al repetirlo,
los ingredientes que ya tienen lote se omiten.
"""

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))
load_dotenv(BASE_DIR / ".env")

MONGO_URI = os.getenv("MONGO_URI")
DATABASE_NAME = os.getenv("DATABASE_NAME")
if not MONGO_URI or not DATABASE_NAME:
    raise SystemExit("Falta configurar MONGO_URI o DATABASE_NAME en .env")

BASE_UNITS = {"g", "ml", "unit"}
MIGRATION_SOURCE = {"type": "legacy_migration"}


def _created_at(ingredient: dict) -> datetime:
    value = ingredient.get("created_at")
    return value if isinstance(value, datetime) else datetime.now(timezone.utc)


def build_plan(db) -> list[dict]:
    plan = []
    cursor = db.ingredients.find({"quantity": {"$gt": 0}}).sort("created_at", 1)

    for ingredient in cursor:
        ingredient_id = str(ingredient["_id"])
        quantity = int(ingredient["quantity"])
        unit = ingredient["unit"]

        if unit not in BASE_UNITS:
            print(f"[OMITIR] {ingredient['name']}: unidad base desconocida '{unit}'")
            continue

        has_any_batch = db.batches.count_documents(
            {"ingredient_id": ingredient_id}, limit=1
        ) > 0
        migration_batch = db.batches.find_one({
            "ingredient_id": ingredient_id,
            "source_document.type": "legacy_migration",
        })

        if has_any_batch and migration_batch is None:
            # Ya tiene lotes creados por el servicio normal: no se toca.
            continue

        has_migration_movement = db.inventory_movements.count_documents({
            "ingredient_id": ingredient_id,
            "source_document.type": "legacy_migration",
        }, limit=1) > 0
        has_history = db.inventory_movements.count_documents(
            {"ingredient_id": ingredient_id}, limit=1
        ) > 0

        batch_doc = None
        if migration_batch is None:
            batch_oid = ObjectId()
            stamp = _created_at(ingredient)
            batch_doc = {
                "_id": batch_oid,
                "ingredient_id": ingredient_id,
                "code": f"LEG-{stamp:%Y%m%d}-{str(batch_oid)[-6:]}",
                "quantity": quantity,
                "unit_base": unit,
                "expiration_date": None,
                "purchase_id": None,
                "source_document": dict(MIGRATION_SOURCE),
                "created_at": stamp,
                "updated_at": stamp,
            }
            batch_id = str(batch_oid)
        else:
            batch_id = str(migration_batch["_id"])

        movement_doc = None
        if not has_history and not has_migration_movement:
            stamp = _created_at(ingredient)
            movement_doc = {
                "_id": ObjectId(),
                "ingredient_id": ingredient_id,
                "batch_id": batch_id,
                "movement_type": "adjustment",
                "quantity": quantity,
                "unit_base": unit,
                "balance_after": quantity,
                "created_at": stamp,
                "user_id": None,
                "source_document": dict(MIGRATION_SOURCE),
                "notes": "Migracion de stock historico",
                "allocations": [{"batch_id": batch_id, "quantity": quantity}],
            }

        plan.append({
            "ingredient_id": ingredient_id,
            "name": ingredient["name"],
            "quantity": quantity,
            "unit": unit,
            "batch": batch_doc,
            "movement": movement_doc,
        })

    return plan


def apply_plan(db, plan: list[dict]) -> None:
    for row in plan:
        if row["batch"] is not None:
            db.batches.insert_one(row["batch"])
        if row["movement"] is not None:
            db.inventory_movements.insert_one(row["movement"])


def verify(db, plan: list[dict]) -> list[str]:
    errors = []

    for ingredient in db.ingredients.find({"quantity": {"$gt": 0}}):
        ingredient_id = str(ingredient["_id"])
        batch_total = sum(
            batch["quantity"]
            for batch in db.batches.find({"ingredient_id": ingredient_id})
        )
        if batch_total != ingredient["quantity"]:
            errors.append(
                f"{ingredient['name']}: stock {ingredient['quantity']} "
                f"!= lotes {batch_total}"
            )

    for row in plan:
        if row["movement"] is None:
            continue
        ingredient_id = row["ingredient_id"]
        ingredient = db.ingredients.find_one({"_id": ObjectId(ingredient_id)})
        movement_total = sum(
            movement["quantity"]
            for movement in db.inventory_movements.find(
                {"ingredient_id": ingredient_id}
            )
        )
        if movement_total != ingredient["quantity"]:
            errors.append(
                f"{row['name']}: stock {ingredient['quantity']} "
                f"!= movimientos {movement_total}"
            )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Escribe en MongoDB. Sin esta opcion solo simula.",
    )
    args = parser.parse_args()

    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    db = client[DATABASE_NAME]

    try:
        plan = build_plan(db)
        print(f"Ingredientes con stock sin lote propio: {len(plan)}")
        print("Lotes a crear:", sum(1 for row in plan if row["batch"] is not None))
        print(
            "Movimientos adjustment a crear:",
            sum(1 for row in plan if row["movement"] is not None),
        )
        for row in plan:
            actions = []
            if row["batch"] is not None:
                actions.append("lote")
            if row["movement"] is not None:
                actions.append("adjustment")
            if not actions:
                continue
            print(f"  {row['name']}: {row['quantity']} {row['unit']} -> {', '.join(actions)}")

        if not args.apply:
            print("\nSIMULACION: no se escribio nada. Usa --apply para ejecutar.")
            return 0

        apply_plan(db, plan)
        errors = verify(db, plan)
        if errors:
            print("\nVERIFICACION FALLIDA:")
            for error in errors:
                print("  ", error)
            return 1

        print("\nVERIFICACION OK: stock == suma de lotes y de movimientos migrados.")
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
