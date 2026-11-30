from pathlib import Path
import sys
import time
import json
from datetime import datetime, timezone, timedelta

import httpx

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from auth_helper import auth_headers  # noqa: E402

BASE = "http://127.0.0.1:8000"
results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append((state, name, detail))
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def body(response):
    try:
        return response.json()
    except Exception:
        return response.text[:200]


def batches(client, iid):
    r = client.get("/api/batches/", params={"ingredient_id": iid})
    return r.json() if r.status_code == 200 else []


def ingredient(client, name):
    r = client.post("/api/ingredients/", json={
        "name": name,
        "category": "Pruebas",
        "quantity": 0,
        "unit": "g",
        "minimum_stock": 0,
    })
    return r.json()["id"]


with httpx.Client(base_url=BASE, timeout=10, headers=auth_headers()) as client:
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

    # Limpieza de una ejecución anterior interrumpida (desactivar, nunca borrar).
    for doc in client.get("/api/ingredients/").json():
        if doc["name"].startswith("PB-TEST-"):
            client.delete(f"/api/ingredients/{doc['id']}")
    for doc in client.get("/api/suppliers/").json():
        if doc["name"] == "PB-TEST-PROV":
            client.delete(f"/api/suppliers/{doc['id']}")

    today = datetime.now(timezone.utc).date()
    near = (today + timedelta(days=7)).isoformat()
    far = (today + timedelta(days=60)).isoformat()
    tomorrow = (today + timedelta(days=1)).isoformat()
    past = (today - timedelta(days=1)).isoformat()

    r = client.post("/api/suppliers/", json={
        "name": "PB-TEST-PROV",
        "contact_name": "Ana",
        "phone": "600000010",
        "email": "pb@test.local",
        "address": "Calle 2",
    })
    check("POST proveedor", r.status_code == 201, json.dumps(body(r), ensure_ascii=False)[:180])
    sid = r.json()["id"]

    i_cerca = ingredient(client, "PB-TEST-CERCANO")
    i_lejos = ingredient(client, "PB-TEST-LEJANO")
    i_sin = ingredient(client, "PB-TEST-SINFECHA")

    # Compra con vencimiento cercano, lejano y sin fecha.
    r = client.post("/api/purchases/", json={
        "supplier_id": sid,
        "notes": "Compra con vencimientos",
        "items": [
            {"ingredient_id": i_cerca, "quantity": 300, "unit": "g", "unit_cost": 1.0, "expiration_date": near},
            {"ingredient_id": i_lejos, "quantity": 500, "unit": "g", "unit_cost": 1.0, "expiration_date": far},
            {"ingredient_id": i_sin, "quantity": 200, "unit": "g", "unit_cost": 1.0},
        ],
    })
    ok = (
        r.status_code == 201
        and r.json().get("status") == "completed"
        and len(r.json().get("items", [])) == 3
    )
    check("POST compra con 3 vencimientos -> 201 completed", ok, json.dumps(body(r), ensure_ascii=False)[:300])
    purchase = r.json()
    pid = purchase["id"]

    exps = [item.get("expiration_date") for item in purchase["items"]]
    check("Respuesta guarda expiration_date por ítem", exps[0] == near + "T00:00:00" and exps[1] == far + "T00:00:00" and exps[2] is None, exps)

    b_cerca = batches(client, i_cerca)
    b_lejos = batches(client, i_lejos)
    b_sin = batches(client, i_sin)
    check("Se creó un lote por ítem con purchase_id", len(b_cerca) == 1 and len(b_lejos) == 1 and len(b_sin) == 1 and all(b["purchase_id"] == pid for b in b_cerca + b_lejos + b_sin), [b["code"] for b in b_cerca + b_lejos + b_sin])

    check("Lotes tienen las fechas correctas", b_cerca[0]["expiration_date"] == near + "T00:00:00" and b_lejos[0]["expiration_date"] == far + "T00:00:00" and b_sin[0]["expiration_date"] is None, [b["expiration_date"] for b in b_cerca + b_lejos + b_sin])

    ms = client.get("/api/inventory-movements/", params={"ingredient_id": i_cerca, "movement_type": "purchase"}).json()
    movement_ok = (
        len(ms) == 1
        and ms[0]["batch_id"] == b_cerca[0]["id"]
        and ms[0]["allocations"] == [{"batch_id": b_cerca[0]["id"], "quantity": 300}]
    )
    check("Movimiento purchase apunta al lote con allocations", movement_ok, json.dumps(ms[0]["allocations"] if ms else [], ensure_ascii=False))

    stocks = [client.get(f"/api/ingredients/{i}").json()["quantity"] for i in (i_cerca, i_lejos, i_sin)]
    check("Stock actualizado por los 3 ítems", stocks == [300, 500, 200], stocks)

    # Segunda compra sobre el mismo ingrediente con vencimiento más cercano.
    r = client.post("/api/purchases/", json={
        "supplier_id": sid,
        "items": [
            {"ingredient_id": i_cerca, "quantity": 100, "unit": "g", "unit_cost": 1.0, "expiration_date": tomorrow},
        ],
    })
    check("Segunda compra con vencimiento más cercano", r.status_code == 201 and r.json()["status"] == "completed", json.dumps(body(r), ensure_ascii=False)[:200])

    bs_before = batches(client, i_cerca)
    nearest = next(b for b in bs_before if b["expiration_date"] == tomorrow + "T00:00:00")

    # Venta que debe consumir primero el lote de mañana.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": i_cerca,
        "movement_type": "sale",
        "quantity": 150,
        "unit_base": "g",
    })
    alloc = r.json().get("allocations", []) if r.status_code == 201 else []
    farther = next(b for b in batches(client, i_cerca) if b["expiration_date"] == near + "T00:00:00")
    fefo_ok = (
        len(alloc) == 2
        and alloc[0] == {"batch_id": nearest["id"], "quantity": 100}
        and alloc[1] == {"batch_id": farther["id"], "quantity": 50}
        and farther["quantity"] == 250
    )
    check("FEFO entre lotes creados por compras", r.status_code == 201 and fefo_ok, json.dumps(alloc, ensure_ascii=False))

    # Vencimiento en el pasado: no se escribe nada.
    i_pasado = ingredient(client, "PB-TEST-PASADO")
    before_count = len(client.get("/api/purchases/", params={"supplier_id": sid}).json())
    r = client.post("/api/purchases/", json={
        "supplier_id": sid,
        "items": [
            {"ingredient_id": i_pasado, "quantity": 100, "unit": "g", "unit_cost": 1.0, "expiration_date": past},
        ],
    })
    after_count = len(client.get("/api/purchases/", params={"supplier_id": sid}).json())
    check("Vencimiento en el pasado -> 422 sin compra", r.status_code == 422 and before_count == after_count == 2, f"{r.status_code} {body(r)} / compras {before_count} -> {after_count}")
    check("Sin stock ni lote creado por compra inválida", client.get(f"/api/ingredients/{i_pasado}").json()["quantity"] == 0 and batches(client, i_pasado) == [], json.dumps(body(r), ensure_ascii=False))

    # Limpieza: desactivar, nunca borrar.
    client.delete(f"/api/suppliers/{sid}")
    ids = [i_cerca, i_lejos, i_sin, i_pasado]
    for i in ids:
        client.delete(f"/api/ingredients/{i}")
    off = [client.get(f"/api/ingredients/{i}").json()["active"] for i in ids]
    check("Limpieza: proveedor e ingredientes desactivados", client.get(f"/api/suppliers/{sid}").json()["active"] is False and all(v is False for v in off), off)

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
