import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pymongo import MongoClient

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app.schemas.ingredient_schema import IngredientCreate, IngredientUpdate
from app.services import ingredient_service
from auth_helper import auth_headers

load_dotenv(Path(PROJECT) / ".env")
db = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000)[
    os.getenv("DATABASE_NAME")
]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def body(response):
    try:
        return response.json()
    except Exception:
        return response.text[:200]


def movements(client, iid):
    return client.get("/api/inventory-movements/", params={"ingredient_id": iid}).json()


def batches(client, iid):
    return client.get("/api/batches/", params={"ingredient_id": iid}).json()


async def main():
    with httpx.Client(base_url=BASE, timeout=15, headers=auth_headers()) as client:
        ready = False
        for _ in range(40):
            try:
                if client.get("/api/health", timeout=1).status_code == 200:
                    ready = True
                    break
            except Exception:
                pass
            time.sleep(0.25)
        check("Servidor disponible", ready)
        if not ready:
            return

        # Creación normal: ingrediente + lote + movimiento en una transacción.
        name_ok = f"IA-TEST-OK-{SUFIX}"
        r = client.post("/api/ingredients/", json={
            "name": name_ok, "category": "Pruebas", "quantity": 1000,
            "unit": "g", "minimum_stock": 0,
        })
        ok = r.status_code == 200 and r.json()["quantity"] == 1000 and r.json()["unit"] == "g"
        check("Creación normal con stock", ok, json.dumps(body(r), ensure_ascii=False)[:200])
        if not ok:
            return
        iid_ok = r.json()["id"]
        check("Creación deja 1 lote y 1 movimiento", len(batches(client, iid_ok)) == 1 and len(movements(client, iid_ok)) == 1)
        check("Movimiento etiquetado como ingredient_creation", movements(client, iid_ok)[0]["source_document"]["type"] == "ingredient_creation")

        # Rollback al crear: forzamos fallo del movimiento.
        name_fail = f"IA-TEST-FAIL-{SUFIX}"
        before = db["ingredients"].count_documents({"name": name_fail})
        original = ingredient_service.register_movement

        async def boom_create(data, session=None, user_id=None):
            raise RuntimeError("Fallo forzado al crear")

        ingredient_service.register_movement = boom_create
        raised = False
        try:
            await ingredient_service.create_ingredient(IngredientCreate(
                name=name_fail, category="Pruebas", quantity=1000,
                unit="g", minimum_stock=0,
            ))
        except RuntimeError as exc:
            raised = "Fallo forzado al crear" in str(exc)
        finally:
            ingredient_service.register_movement = original

        after = db["ingredients"].count_documents({"name": name_fail})
        check("Rollback creación: error propagado", raised)
        check("Rollback creación: ingrediente no queda", before == 0 and after == 0, f"antes={before} despues={after}")

        # Edición normal: cambia categoría y cantidad con ajuste.
        r = client.put(f"/api/ingredients/{iid_ok}", json={
            "category": "IA-NUEVA", "quantity": 2, "unit": "kg",
        })
        ok = r.status_code == 200 and r.json()["quantity"] == 2000 and r.json()["category"] == "IA-NUEVA"
        check("Edición normal de cantidad y categoría", ok, json.dumps(body(r), ensure_ascii=False)[:200])
        movs = movements(client, iid_ok)
        check("Edición deja un segundo movimiento", len(movs) == 2 and movs[0]["quantity"] == 1000 and movs[0]["source_document"]["type"] == "ingredient_update", len(movs))
        check("Suma de lotes queda en 2000 g", sum(b["quantity"] for b in batches(client, iid_ok)) == 2000, batches(client, iid_ok))

        # Rollback al editar: forzamos fallo y comprobamos que nada cambió.
        name_rollback = f"IA-TEST-ROLL-{SUFIX}"
        r = client.post("/api/ingredients/", json={
            "name": name_rollback, "category": "IA-ORIGINAL", "quantity": 1000,
            "unit": "g", "minimum_stock": 0,
        })
        iid_rollback = r.json()["id"]
        mov_before = len(movements(client, iid_rollback))

        async def boom_update(data, session=None, user_id=None):
            raise RuntimeError("Fallo forzado al editar")

        ingredient_service.register_movement = boom_update
        raised2 = False
        try:
            await ingredient_service.update_ingredient(
                iid_rollback,
                IngredientUpdate(category="IA-CAMBIADA", quantity=2000),
            )
        except RuntimeError as exc:
            raised2 = "Fallo forzado al editar" in str(exc)
        finally:
            ingredient_service.register_movement = original

        after_doc = client.get(f"/api/ingredients/{iid_rollback}").json()
        check("Rollback edición: error propagado", raised2)
        check("Rollback edición: categoría intacta", after_doc["category"] == "IA-ORIGINAL", after_doc["category"])
        check("Rollback edición: stock intacto", after_doc["quantity"] == 1000, after_doc["quantity"])
        check("Rollback edición: sin movimiento nuevo", len(movements(client, iid_rollback)) == mov_before)
        check("Rollback edición: lote intacto", batches(client, iid_rollback)[0]["quantity"] == 1000)

        # Limpieza: solo desactivar, sin borrar.
        for iid in (iid_ok, iid_rollback):
            client.delete(f"/api/ingredients/{iid}")
        activos = [d["name"] for d in client.get("/api/ingredients/").json()]
        check("Limpieza: ingredientes de prueba desactivados", name_ok not in activos and name_rollback not in activos)

    passed = sum(1 for s in results if s == "PASS")
    failed = len(results) - passed
    print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")


asyncio.run(main())
