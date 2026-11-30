import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
load_dotenv(Path(PROJECT) / ".env")

from auth_helper import auth_headers  # noqa: E402

sync_db = MongoClient(
    os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000
)[os.getenv("DATABASE_NAME")]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
PASSWORD = "ReportsTest123!"
results = []
ingredient_id = None
far_ingredient_id = None
supplier_id = None
recipe_id = None
user_ids = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=200):
    try:
        return json.dumps(response.json(), ensure_ascii=False, default=str)[:limit]
    except Exception:
        return response.text[:limit]


def login(client, username):
    r = client.post("/api/auth/login", json={
        "username": username, "password": PASSWORD,
    })
    assert r.status_code == 200, brief(r)
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


with httpx.Client(base_url=BASE, timeout=20, headers=auth_headers()) as admin:
    ready = False
    for _ in range(40):
        try:
            if admin.get("/api/health", timeout=1).status_code == 200:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.25)
    check("Servidor disponible", ready)
    if not ready:
        sys.exit(1)

    r = admin.post("/api/suppliers/", json={"name": f"REP-S-{SUFIX}"})
    check("Admin crea proveedor", r.status_code in (200, 201), brief(r))
    supplier_id = r.json()["id"]

    r = admin.post("/api/ingredients/", json={
        "name": f"REP-G-{SUFIX}", "category": "Pruebas", "quantity": 0,
        "unit": "g", "minimum_stock": 0,
    })
    check("Admin crea ingrediente", r.status_code in (200, 201), brief(r))
    ingredient_id = r.json()["id"]

    today = datetime.now(timezone.utc).date()
    exp_near = (today + timedelta(days=2)).isoformat()
    exp_far = (today + timedelta(days=30)).isoformat()

    r = admin.post("/api/ingredients/", json={
        "name": f"REP-G-FAR-{SUFIX}", "category": "Pruebas", "quantity": 0,
        "unit": "g", "minimum_stock": 0,
    })
    check("Admin crea ingrediente lejano", r.status_code in (200, 201), brief(r))
    far_ingredient_id = r.json()["id"]

    def purchase(ingredient, expiration):
        return admin.post("/api/purchases/", json={
            "supplier_id": supplier_id,
            "items": [{
                "ingredient_id": ingredient, "quantity": 1000,
                "unit": "g", "unit_cost": 1.0,
                "expiration_date": expiration,
            }],
        })

    r = purchase(ingredient_id, exp_near)
    check("Compra con vencimiento cercano", r.status_code == 201, brief(r))
    r = purchase(far_ingredient_id, exp_far)
    check("Compra con vencimiento lejano", r.status_code == 201, brief(r))

    r = admin.get("/api/batches/", params={"ingredient_id": ingredient_id})
    check(
        "Se creó lote cercano",
        r.status_code == 200 and len(r.json()) == 1,
        brief(r),
    )
    near_batch = r.json()[0] if r.status_code == 200 and r.json() else None
    r = admin.get("/api/batches/", params={"ingredient_id": far_ingredient_id})
    check(
        "Se creó lote lejano",
        r.status_code == 200 and len(r.json()) == 1,
        brief(r),
    )
    far_batch = r.json()[0] if r.status_code == 200 and r.json() else None

    r = admin.post("/api/recipes/", json={
        "name": f"REP-PLATO-{SUFIX}", "price": 7.5,
        "ingredients": [
            {"ingredient_id": ingredient_id, "quantity": 100, "unit": "g"}
        ],
    })
    check("Admin crea receta", r.status_code == 201, brief(r))
    recipe_id = r.json()["id"]

    for _ in range(3):
        r = admin.post("/api/sales/", json={
            "recipe_id": recipe_id, "quantity": 1,
        })
        check("Admin registra venta", r.status_code == 201, brief(r))

    r = admin.get("/api/reports/sales-summary", params={
        "start_date": today.isoformat(), "end_date": today.isoformat(),
    })
    summary = r.json() if r.status_code == 200 else {}
    check("Resumen de ventas disponible", r.status_code == 200, brief(r))
    check(
        "Resumen incluye las 3 ventas del día",
        summary.get("sales_count", 0) >= 3
        and summary.get("dishes_sold", 0) >= 3
        and summary.get("revenue", 0) >= 22.5,
        brief(r),
    )
    check(
        "Resumen trae desglose por día",
        len(summary.get("by_day", [])) >= 1
        and summary["by_day"][0]["date"] == today.isoformat(),
        brief(r),
    )

    r = admin.get("/api/reports/top-recipes", params={
        "limit": 5,
        "start_date": today.isoformat(),
        "end_date": today.isoformat(),
    })
    rows = r.json() if r.status_code == 200 else []
    top = next((x for x in rows if x["recipe_id"] == recipe_id), None)
    check("Top de platos disponible", r.status_code == 200, brief(r))
    check(
        "Top incluye el plato de prueba",
        top is not None and top["dishes_sold"] >= 3 and top["revenue"] >= 22.5,
        brief(r),
    )

    r = admin.get("/api/reports/expiring-batches", params={"days": 7})
    rows = r.json() if r.status_code == 200 else []
    check("Reporte de lotes disponible", r.status_code == 200, brief(r))
    near_row = next(
        (x for x in rows if near_batch and x["batch_id"] == near_batch["id"]),
        None,
    )
    check(
        "Lote próximo a vencer aparece",
        near_row is not None and 0 <= near_row["days_until_expiration"] <= 2,
        brief(r, 400),
    )
    check(
        "Lote lejano no aparece",
        far_batch is None
        or all(x["batch_id"] != far_batch["id"] for x in rows),
        brief(r, 400),
    )

    r = admin.get("/api/sales/", params={
        "recipe_id": recipe_id, "limit": 2, "skip": 0,
    })
    first_page = [x["id"] for x in r.json()] if r.status_code == 200 else []
    r = admin.get("/api/sales/", params={
        "recipe_id": recipe_id, "limit": 2, "skip": 2,
    })
    second_page = [x["id"] for x in r.json()] if r.status_code == 200 else []
    check("Primera página de ventas", len(first_page) == 2, brief(r))
    check("Segunda página de ventas", len(second_page) == 1, brief(r))
    check(
        "Las páginas no se repiten",
        not set(first_page) & set(second_page),
        f"{first_page} / {second_page}",
    )

    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    r = admin.get("/api/sales/", params={
        "recipe_id": recipe_id, "start_date": today.isoformat(),
        "end_date": today.isoformat(),
    })
    check(
        "Filtro de fecha incluye el día correcto",
        r.status_code == 200 and len(r.json()) == 3,
        brief(r),
    )
    r = admin.get("/api/sales/", params={
        "recipe_id": recipe_id, "start_date": tomorrow,
    })
    check(
        "Filtro de fecha futura devuelve 0",
        r.status_code == 200 and r.json() == [],
        brief(r),
    )
    r = admin.get("/api/sales/", params={
        "recipe_id": recipe_id, "end_date": yesterday,
    })
    check(
        "Filtro de fecha pasada devuelve 0",
        r.status_code == 200 and r.json() == [],
        brief(r),
    )
    r = admin.get("/api/sales/", params={
        "start_date": tomorrow, "end_date": today,
    })
    check("Rango invertido se rechaza", r.status_code == 422, brief(r))

    for role in ("cajero", "mesero"):
        username = f"report_{role}_{SUFIX}"
        r = admin.post("/api/auth/register", json={
            "username": username, "password": PASSWORD, "role": role,
        })
        check(f"Admin crea {role}", r.status_code == 201, brief(r))
        if r.status_code == 201:
            user_ids.append(r.json()["id"])

    cashier_headers = login(admin, f"report_cajero_{SUFIX}")
    waiter_headers = login(admin, f"report_mesero_{SUFIX}")
    with httpx.Client(base_url=BASE, timeout=20, headers=cashier_headers) as cashier:
        r = cashier.get("/api/reports/sales-summary")
        check("Cajero puede ver reportes", r.status_code == 200, brief(r))
    with httpx.Client(base_url=BASE, timeout=20, headers=waiter_headers) as waiter:
        r = waiter.get("/api/reports/sales-summary")
        check("Mesero no puede ver reportes", r.status_code == 403, brief(r))

    if recipe_id:
        admin.delete(f"/api/recipes/{recipe_id}")
    if ingredient_id:
        admin.delete(f"/api/ingredients/{ingredient_id}")
    if far_ingredient_id:
        admin.delete(f"/api/ingredients/{far_ingredient_id}")
    if supplier_id:
        admin.delete(f"/api/suppliers/{supplier_id}")
    for uid in user_ids:
        sync_db["users"].update_one(
            {"_id": ObjectId(uid)}, {"$set": {"active": False}}
        )
    still_active = [
        u["username"] for u in sync_db["users"].find(
            {"_id": {"$in": [ObjectId(u) for u in user_ids]}, "active": True}
        )
    ]
    check("Limpieza: usuarios desactivados", still_active == [], still_active)

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
