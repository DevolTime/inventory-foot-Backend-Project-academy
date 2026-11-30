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

    today = datetime.now(timezone.utc).date()
    near = (today + timedelta(days=7)).isoformat()
    far = (today + timedelta(days=60)).isoformat()
    past = (today - timedelta(days=1)).isoformat()

    # Ingrediente con stock inicial: crea su primer lote automáticamente.
    r = client.post("/api/ingredients/", json={
        "name": "BATCH-TEST-FEFO",
        "category": "Pruebas",
        "quantity": 1000,
        "unit": "g",
        "minimum_stock": 0,
    })
    check("POST ingrediente 1000 g", r.status_code == 200 and r.json().get("quantity") == 1000, json.dumps(body(r), ensure_ascii=False)[:200])
    iid = r.json()["id"]

    bs = batches(client, iid)
    check("Stock inicial crea 1 lote sin vencimiento", len(bs) == 1 and bs[0]["quantity"] == 1000 and bs[0]["expiration_date"] is None, json.dumps(bs, ensure_ascii=False, default=str)[:250])
    batch_a = bs[0]["id"]

    # Entrada con vencimiento lejano.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 500,
        "unit_base": "g",
        "expiration_date": far,
    })
    check("Compra +500 con vencimiento lejano", r.status_code == 201 and r.json().get("balance_after") == 1500, json.dumps(body(r), ensure_ascii=False)[:250])

    # Entrada con vencimiento cercano.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 300,
        "unit_base": "g",
        "expiration_date": near,
    })
    check("Compra +300 con vencimiento cercano", r.status_code == 201 and r.json().get("balance_after") == 1800, json.dumps(body(r), ensure_ascii=False)[:250])

    bs = batches(client, iid)
    order_ok = len(bs) == 3 and bs[0]["quantity"] == 300 and bs[1]["quantity"] == 500 and bs[2]["quantity"] == 1000
    check("GET lotes ordenados FEFO (cercano, lejano, sin fecha)", order_ok, [(b["quantity"], b["expiration_date"]) for b in bs])
    batch_c = bs[0]["id"]
    batch_b = bs[1]["id"]

    # Salida que cruza dos lotes.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "sale",
        "quantity": 400,
        "unit_base": "g",
    })
    alloc = r.json().get("allocations", []) if r.status_code == 201 else []
    alloc_ok = (
        len(alloc) == 2
        and alloc[0]["batch_id"] == batch_c and alloc[0]["quantity"] == 300
        and alloc[1]["batch_id"] == batch_b and alloc[1]["quantity"] == 100
    )
    check("Venta 400 reparte FEFO 300 + 100", r.status_code == 201 and alloc_ok, json.dumps(alloc, ensure_ascii=False))

    bs = batches(client, iid)
    qty = {b["id"]: b["quantity"] for b in bs}
    check("Lotes tras la venta: C=0, B=400, A=1000", qty.get(batch_c) is None and qty.get(batch_b) == 400 and qty.get(batch_a) == 1000, qty)

    stock = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    total = sum(b["quantity"] for b in batches(client, iid))
    check("Invariante: stock == suma de lotes", stock == 1400 and total == 1400, f"stock={stock}, suma={total}")

    # Entrada sobre lote existente.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 200,
        "unit_base": "g",
        "batch_id": batch_b,
    })
    check("Entrada con batch_id aumenta ese lote", r.status_code == 201 and r.json().get("allocations") == [{"batch_id": batch_b, "quantity": 200}], json.dumps(body(r), ensure_ascii=False)[:250])
    bs = batches(client, iid)
    check("No se creó un lote nuevo", len(bs) == 2 and next(b["quantity"] for b in bs if b["id"] == batch_b) == 600, [(b["code"], b["quantity"]) for b in bs])

    # Vencimiento en el pasado.
    before = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 100,
        "unit_base": "g",
        "expiration_date": past,
    })
    after = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    check("Vencimiento en el pasado -> 422 sin cambios", r.status_code == 422 and before == after == 1600, f"{r.status_code} {body(r)} / stock {after}")

    # Lote de otro ingrediente.
    r2 = client.post("/api/ingredients/", json={
        "name": "BATCH-TEST-OTRO",
        "category": "Pruebas",
        "quantity": 100,
        "unit": "g",
        "minimum_stock": 0,
    })
    iid2 = r2.json()["id"]
    other_batch = batches(client, iid2)[0]["id"]
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 100,
        "unit_base": "g",
        "batch_id": other_batch,
    })
    check("batch_id de otro ingrediente -> 422", r.status_code == 422, json.dumps(body(r), ensure_ascii=False))

    # Salida mayor al stock.
    before = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    bs_before = batches(client, iid)
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "sale",
        "quantity": 2000,
        "unit_base": "g",
    })
    after = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    bs_after = batches(client, iid)
    check("Venta 2000 con stock 1600 -> 409 sin cambios", r.status_code == 409 and before == after == 1600 and bs_before == bs_after, f"{r.status_code} {body(r)} / stock {after}")

    # ID inválido en consulta de lotes.
    r = client.get("/api/batches/", params={"ingredient_id": "no-es-un-id"})
    check("ID inválido en /api/batches -> 400", r.status_code == 400, json.dumps(body(r), ensure_ascii=False))

    # Limpieza: desactivar, nunca borrar.
    client.delete(f"/api/ingredients/{iid}")
    client.delete(f"/api/ingredients/{iid2}")
    off1 = client.get(f"/api/ingredients/{iid}").json()["active"]
    off2 = client.get(f"/api/ingredients/{iid2}").json()["active"]
    check("Limpieza: ingredientes desactivados", off1 is False and off2 is False, f"{off1}, {off2}")

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
