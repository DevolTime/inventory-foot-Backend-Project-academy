import asyncio
import json
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
from bson import ObjectId
from dotenv import load_dotenv
from pymongo import MongoClient

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
load_dotenv(Path(PROJECT) / ".env")

from app.schemas.sale_schema import SaleCreate  # noqa: E402
from app.services import sale_service  # noqa: E402
from auth_helper import auth_headers  # noqa: E402

sync_db = MongoClient(
    os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000
)[os.getenv("DATABASE_NAME")]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
results = []
ingredient_ids = []
recipe_ids = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=250):
    try:
        return json.dumps(response.json(), ensure_ascii=False, default=str)[:limit]
    except Exception:
        return response.text[:limit]


def ingredient(client, name, quantity, unit):
    r = client.post("/api/ingredients/", json={
        "name": name,
        "category": "Pruebas",
        "quantity": quantity,
        "unit": unit,
        "minimum_stock": 0,
    })
    iid = r.json()["id"]
    ingredient_ids.append(iid)
    return iid


def recipe(client, name, price, items):
    r = client.post("/api/recipes/", json={
        "name": name,
        "price": price,
        "ingredients": items,
    })
    rid = r.json()["id"]
    recipe_ids.append(rid)
    return rid


def movements(client, iid):
    return client.get(
        "/api/inventory-movements/",
        params={"ingredient_id": iid, "limit": 500},
    ).json()


def sales(client, **params):
    return client.get("/api/sales/", params=params).json()


with httpx.Client(base_url=BASE, timeout=20, headers=auth_headers()) as client:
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
        sys.exit(1)

    admin_id = client.get("/api/auth/me").json()["id"]

    i_g = ingredient(client, f"SALE-G-{SUFIX}", 1000, "g")
    i_ml = ingredient(client, f"SALE-ML-{SUFIX}", 1000, "ml")
    i_u = ingredient(client, f"SALE-U-{SUFIX}", 10, "unit")

    recipe_name = f"SALE-PLATO-{SUFIX}"
    rid = recipe(client, recipe_name, 10, [
        {"ingredient_id": i_g, "quantity": 200, "unit": "g"},
        {"ingredient_id": i_ml, "quantity": 500, "unit": "ml"},
    ])

    r = client.post("/api/sales/", json={
        "recipe_id": rid,
        "quantity": 2,
        "notes": "Mesa 4",
    })
    ok = (
        r.status_code == 201
        and r.json()["total_price"] == 20
        and r.json()["user_id"] == admin_id
        and r.json()["status"] == "completed"
        and r.json()["recipe_name"] == recipe_name
    )
    check("POST venta de 2 platos -> 201", ok, brief(r))
    sale_id = r.json()["id"]

    g_stock = client.get(f"/api/ingredients/{i_g}").json()["quantity"]
    ml_stock = client.get(f"/api/ingredients/{i_ml}").json()["quantity"]
    check(
        "Stock descontado por plato",
        g_stock == 600 and ml_stock == 0,
        f"g={g_stock}, ml={ml_stock}",
    )

    items = r.json()["items"]
    check(
        "Venta guarda consumo por ingrediente y lotes",
        len(items) == 2
        and items[0]["quantity"] == 400
        and items[1]["quantity"] == 1000
        and all(
            sum(a["quantity"] for a in item["allocations"])
            == item["quantity"]
            for item in items
        ),
        [(i["ingredient_id"], i["quantity"]) for i in items],
    )

    mg = [m for m in movements(client, i_g) if m["movement_type"] == "sale"]
    mm = [m for m in movements(client, i_ml) if m["movement_type"] == "sale"]
    check(
        "Movimientos de venta con usuario y documento correctos",
        len(mg) == 1
        and len(mm) == 1
        and mg[0]["quantity"] == -400
        and mm[0]["quantity"] == -1000
        and mg[0]["user_id"] == admin_id
        and mg[0]["source_document"] == {"type": "sale", "id": sale_id},
        [(m["quantity"], m["user_id"], m["source_document"]) for m in mg + mm],
    )

    # La API valida vencimientos en UTC; usamos +2 días para evitar
    # que la medianoche local ya esté en el pasado en UTC.
    future = (datetime.now(timezone.utc).date() + timedelta(days=2)).isoformat()
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": i_g,
        "movement_type": "purchase",
        "quantity": 300,
        "unit_base": "g",
        "expiration_date": future,
    })
    check(
        "Compra con lote futuro -> 201 con asignación",
        r.status_code == 201 and bool(r.json().get("allocations")),
        brief(r),
    )
    near_batch = r.json()["allocations"][0]["batch_id"]
    rid2 = recipe(client, f"SALE-FEFO-{SUFIX}", 5, [
        {"ingredient_id": i_g, "quantity": 200, "unit": "g"},
    ])
    r = client.post("/api/sales/", json={"recipe_id": rid2, "quantity": 1})
    alloc = r.json()["items"][0]["allocations"] if r.status_code == 201 else []
    check(
        "Venta consume primero el lote cercano (FEFO)",
        r.status_code == 201
        and bool(alloc)
        and alloc[0]["batch_id"] == near_batch
        and alloc[0]["quantity"] == 200,
        alloc,
    )
    bs = client.get("/api/batches/", params={"ingredient_id": i_g}).json()
    near_after = next((b["quantity"] for b in bs if b["id"] == near_batch), None)
    check("Lote cercano queda con 100", near_after == 100, near_after)

    i_exp = ingredient(client, f"SALE-EXPIRED-{SUFIX}", 0, "g")
    past = datetime.now(timezone.utc) - timedelta(days=1)
    sync_db["batches"].insert_one({
        "ingredient_id": i_exp,
        "code": f"EXP-{SUFIX}",
        "quantity": 100,
        "unit_base": "g",
        "expiration_date": past,
        "purchase_id": None,
        "source_document": None,
        "created_at": past,
        "updated_at": past,
    })
    sync_db["ingredients"].update_one(
        {"_id": ObjectId(i_exp)}, {"$set": {"quantity": 100}}
    )
    rid_exp = recipe(client, f"SALE-VENCIDO-{SUFIX}", 1, [
        {"ingredient_id": i_exp, "quantity": 50, "unit": "g"},
    ])
    r = client.post("/api/sales/", json={"recipe_id": rid_exp, "quantity": 1})
    stock_exp = client.get(f"/api/ingredients/{i_exp}").json()["quantity"]
    check(
        "Lote vencido -> 409 sin consumir ni vender",
        r.status_code == 409
        and stock_exp == 100
        and sales(client, recipe_id=rid_exp) == [],
        f"{r.status_code} {brief(r)} / stock={stock_exp}",
    )
    exp_sale_movs = [
        m for m in movements(client, i_exp) if m["movement_type"] == "sale"
    ]
    check("Sin movimientos por venta vencida", exp_sale_movs == [], exp_sale_movs)

    i_low = ingredient(client, f"SALE-LOW-{SUFIX}", 100, "g")
    rid_low = recipe(client, f"SALE-SIN-STOCK-{SUFIX}", 1, [
        {"ingredient_id": i_low, "quantity": 200, "unit": "g"},
    ])
    r = client.post("/api/sales/", json={"recipe_id": rid_low, "quantity": 1})
    stock_low = client.get(f"/api/ingredients/{i_low}").json()["quantity"]
    check(
        "Stock insuficiente -> 409 sin cambios",
        r.status_code == 409
        and stock_low == 100
        and sales(client, recipe_id=rid_low) == [],
        f"{r.status_code} {brief(r)} / stock={stock_low}",
    )

    client.delete(f"/api/recipes/{rid2}")
    r = client.post("/api/sales/", json={"recipe_id": rid2, "quantity": 1})
    check("Receta inactiva -> 409", r.status_code == 409, brief(r))

    r = client.put(f"/api/recipes/{rid}", json={
        "price": 99,
        "ingredients": [
            {"ingredient_id": i_u, "quantity": 1, "unit": "unit"}
        ],
    })
    old_sale = client.get(f"/api/sales/{sale_id}").json()
    check(
        "Venta antigua conserva precio e ingredientes",
        r.status_code == 200
        and old_sale["unit_price"] == 10
        and old_sale["total_price"] == 20
        and [i["ingredient_id"] for i in old_sale["items"]] == [i_g, i_ml],
        [(old_sale["unit_price"], old_sale["total_price"])],
    )

    by_user = sales(client, user_id=admin_id, limit=500)
    by_recipe = sales(client, recipe_id=rid, limit=500)
    check(
        "Filtro user_id devuelve ventas del usuario",
        any(s["id"] == sale_id for s in by_user)
        and all(s["user_id"] == admin_id for s in by_user),
        len(by_user),
    )
    check(
        "Filtro recipe_id devuelve ventas de la receta",
        any(s["id"] == sale_id for s in by_recipe)
        and all(s["recipe_id"] == rid for s in by_recipe),
        len(by_recipe),
    )

    r = client.post("/api/sales/", json={
        "recipe_id": "000000000000000000000000", "quantity": 1
    })
    check("Receta inexistente -> 404", r.status_code == 404, brief(r))
    r = client.post("/api/sales/", json={
        "recipe_id": "no-es-un-id", "quantity": 1
    })
    check("ID inválido -> 400", r.status_code == 400, brief(r))
    r = client.post("/api/sales/", json={"recipe_id": rid, "quantity": 0})
    check("Cantidad 0 -> 422", r.status_code == 422, brief(r))
    with httpx.Client(base_url=BASE, timeout=10) as anon:
        r = anon.get("/api/sales/")
    check("Sin token -> 401", r.status_code == 401, brief(r))

    # Rollback real: falla el segundo ingrediente dentro de la transacción.
    rb1 = ingredient(client, f"SALE-RB1-{SUFIX}", 1000, "g")
    rb2 = ingredient(client, f"SALE-RB2-{SUFIX}", 1000, "g")
    rb_rid = recipe(client, f"SALE-ROLLBACK-{SUFIX}", 7, [
        {"ingredient_id": rb1, "quantity": 100, "unit": "g"},
        {"ingredient_id": rb2, "quantity": 100, "unit": "g"},
    ])

    def snapshot():
        return {
            "sales": len(sales(client, recipe_id=rb_rid)),
            "movements": [
                len([m for m in movements(client, i) if m["movement_type"] == "sale"])
                for i in (rb1, rb2)
            ],
            "stocks": [
                client.get(f"/api/ingredients/{i}").json()["quantity"]
                for i in (rb1, rb2)
            ],
        }

    before = snapshot()
    original = sale_service.register_movement
    calls = {"n": 0}

    async def flaky(data, session=None, user_id=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Fallo forzado en el 2º ingrediente")
        return await original(data, session=session, user_id=user_id)

    sale_service.register_movement = flaky

    async def attempt():
        return await sale_service.create_sale(
            SaleCreate(recipe_id=rb_rid, quantity=1), admin_id
        )

    forced = False
    try:
        asyncio.run(attempt())
    except RuntimeError as exc:
        forced = "Fallo forzado" in str(exc)
    finally:
        sale_service.register_movement = original

    check(
        "Fallo forzado en el 2º ingrediente",
        forced and calls["n"] == 2,
        f"llamadas={calls['n']}",
    )
    after = snapshot()
    check(
        "Rollback: venta, movimientos y stock intactos",
        after == before,
        f"antes={before} despues={after}",
    )

    for one_rid in recipe_ids:
        client.delete(f"/api/recipes/{one_rid}")
    for one_iid in ingredient_ids:
        client.delete(f"/api/ingredients/{one_iid}")
    recetas_activas = [
        client.get(f"/api/recipes/{one_rid}").json()["active"]
        for one_rid in recipe_ids
    ]
    ingredientes_activos = [
        client.get(f"/api/ingredients/{one_iid}").json()["active"]
        for one_iid in ingredient_ids
    ]
    check(
        "Limpieza: todo desactivado, nada borrado",
        not any(recetas_activas) and not any(ingredientes_activos),
        f"recetas={recetas_activas}, ingredientes={ingredientes_activos}",
    )

passed = sum(1 for state in results if state == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
