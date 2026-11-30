from pathlib import Path
import asyncio
import sys
import time
import json

import httpx

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app.services import purchase_service
from app.schemas.purchase_schema import PurchaseCreate
from auth_helper import auth_headers

BASE = "http://127.0.0.1:8000"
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


def ingredient(client, name):
    r = client.post("/api/ingredients/", json={
        "name": name, "category": "Pruebas", "quantity": 0,
        "unit": "g", "minimum_stock": 0,
    })
    assert r.status_code == 200, body(r)
    return r.json()["id"]


def snapshot(client, sid, ids):
    return {
        "purchases": len(client.get("/api/purchases/", params={"supplier_id": sid}).json()),
        "movements": [len(client.get("/api/inventory-movements/", params={"ingredient_id": iid}).json()) for iid in ids],
        "batches": [len(client.get("/api/batches/", params={"ingredient_id": iid}).json()) for iid in ids],
        "stocks": [client.get(f"/api/ingredients/{iid}").json()["quantity"] for iid in ids],
    }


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
        sys.exit(1)

    for doc in client.get("/api/ingredients/").json():
        if doc["name"].startswith("TX-TEST-"):
            client.delete(f"/api/ingredients/{doc['id']}")
    for doc in client.get("/api/suppliers/").json():
        if doc["name"] == "TX-TEST-PROV":
            client.delete(f"/api/suppliers/{doc['id']}")

    r = client.post("/api/suppliers/", json={
        "name": "TX-TEST-PROV", "contact_name": "Ana", "phone": "600000099",
        "email": "tx@test.local", "address": "Calle 9",
    })
    sid = r.json()["id"]
    i1 = ingredient(client, "TX-TEST-A")
    i2 = ingredient(client, "TX-TEST-B")
    ids = [i1, i2]

    before = snapshot(client, sid, ids)
    check("Estado inicial vacío", before["purchases"] == 0 and before["movements"] == [0, 0] and before["stocks"] == [0, 0], json.dumps(before))

    original = purchase_service.register_movement
    calls = {"n": 0}

    async def flaky(data, session=None, user_id=None):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Fallo forzado en el segundo item")
        return await original(data, session=session, user_id=user_id)

    purchase_service.register_movement = flaky

    async def attempt():
        return await purchase_service.create_purchase(PurchaseCreate(
            supplier_id=sid,
            items=[
                {"ingredient_id": i1, "quantity": 100, "unit": "g", "unit_cost": 1.0},
                {"ingredient_id": i2, "quantity": 100, "unit": "g", "unit_cost": 1.0},
            ],
        ))

    forced = False
    try:
        asyncio.run(attempt())
    except RuntimeError as exc:
        forced = "Fallo forzado" in str(exc)
    finally:
        purchase_service.register_movement = original

    check("Fallo forzado en el 2º item", forced and calls["n"] == 2, f"llamadas={calls['n']}")

    after = snapshot(client, sid, ids)
    check("Rollback: compra no registrada", after["purchases"] == 0, json.dumps(after))
    check("Rollback: sin movimientos", after["movements"] == [0, 0], after["movements"])
    check("Rollback: sin lotes", after["batches"] == [0, 0], after["batches"])
    check("Rollback: stock intacto", after["stocks"] == [0, 0], after["stocks"])

    # Después del rollback, una compra normal debe confirmarse (commit).
    r = client.post("/api/purchases/", json={
        "supplier_id": sid,
        "items": [
            {"ingredient_id": i1, "quantity": 100, "unit": "g", "unit_cost": 1.0},
            {"ingredient_id": i2, "quantity": 200, "unit": "g", "unit_cost": 1.0},
        ],
    })
    ok = r.status_code == 201 and r.json()["status"] == "completed"
    check("Compra normal confirmada tras rollback", ok, json.dumps(body(r), ensure_ascii=False)[:200])
    check("Commit deja stock y lotes", [client.get(f"/api/ingredients/{iid}").json()["quantity"] for iid in ids] == [100, 200] and all(len(client.get("/api/batches/", params={"ingredient_id": iid}).json()) == 1 for iid in ids))

    for iid in ids:
        client.delete(f"/api/ingredients/{iid}")
    client.delete(f"/api/suppliers/{sid}")
    check("Limpieza: desactivados", all(client.get(f"/api/ingredients/{iid}").json()["active"] is False for iid in ids) and client.get(f"/api/suppliers/{sid}").json()["active"] is False)

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
