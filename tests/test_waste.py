from pathlib import Path
import sys
import time
import json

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


def ingredient(client, name, qty=1000):
    r = client.post("/api/ingredients/", json={
        "name": name,
        "category": "Pruebas",
        "quantity": qty,
        "unit": "g",
        "minimum_stock": 0,
    })
    assert r.status_code == 200, body(r)
    return r.json()["id"]


def batches(client, iid):
    r = client.get("/api/batches/", params={"ingredient_id": iid})
    return r.json() if r.status_code == 200 else []


def waste(client, iid, qty, reason="expired", batch_id=None, notes=None):
    payload = {
        "ingredient_id": iid,
        "quantity": qty,
        "unit_base": "g",
        "reason": reason,
    }
    if batch_id:
        payload["batch_id"] = batch_id
    if notes:
        payload["notes"] = notes
    return client.post("/api/waste/", json=payload)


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

    # Limpieza de ejecuciones anteriores interrumpidas.
    for doc in client.get("/api/ingredients/").json():
        if doc["name"].startswith("WASTE-TEST-"):
            client.delete(f"/api/ingredients/{doc['id']}")

    iid = ingredient(client, "WASTE-TEST-PRINCIPAL", 1000)
    bs = batches(client, iid)
    check("Ingrediente de prueba con 1 lote inicial", len(bs) == 1 and bs[0]["quantity"] == 1000, bs)
    bid = bs[0]["id"]

    # Merma con lote explícito.
    r = waste(client, iid, 200, "expired", bid, "Caducado")
    ok = (
        r.status_code == 201
        and r.json()["movement_type"] == "waste"
        and r.json()["quantity"] == -200
        and r.json()["balance_after"] == 800
        and r.json()["source_document"] == {"type": "waste", "reason": "expired"}
        and r.json()["allocations"] == [{"batch_id": bid, "quantity": 200}]
    )
    check("Merma por vencimiento con batch_id", ok, json.dumps(body(r), ensure_ascii=False)[:300])
    check("Stock y lote descontados", client.get(f"/api/ingredients/{iid}").json()["quantity"] == 800 and batches(client, iid)[0]["quantity"] == 800)

    # Merma sin lote: FEFO automático.
    r = waste(client, iid, 300, "damaged")
    ok = (
        r.status_code == 201
        and r.json()["batch_id"] is None
        and r.json()["quantity"] == -300
        and r.json()["balance_after"] == 500
        and r.json()["allocations"] == [{"batch_id": bid, "quantity": 300}]
    )
    check("Merma sin batch_id usa FEFO", ok, json.dumps(body(r), ensure_ascii=False)[:300])

    # Los otros dos motivos también son válidos.
    r1 = waste(client, iid, 50, "preparation")
    r2 = waste(client, iid, 50, "other")
    check("Motivos preparation y other aceptados", r1.status_code == 201 and r2.status_code == 201 and r2.json()["balance_after"] == 400, f"{r1.status_code} / {r2.status_code}")

    # Listado solo de mermas y filtros.
    all_wastes = client.get("/api/waste/", params={"ingredient_id": iid}).json()
    check("GET /api/waste/ solo devuelve mermas", len(all_wastes) == 4 and all(m["movement_type"] == "waste" for m in all_wastes), [m["movement_type"] for m in all_wastes])
    expired = client.get("/api/waste/", params={"ingredient_id": iid, "reason": "expired"}).json()
    damaged = client.get("/api/waste/", params={"ingredient_id": iid, "reason": "damaged"}).json()
    check("Filtro por motivo", len(expired) == 1 and len(damaged) == 1 and expired[0]["source_document"]["reason"] == "expired", (len(expired), len(damaged)))

    # Ventas no aparecen como mermas.
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "sale",
        "quantity": 10,
        "unit_base": "g",
    })
    after_sale = client.get("/api/waste/", params={"ingredient_id": iid}).json()
    check("Venta no se lista como merma", r.status_code == 201 and len(after_sale) == 4, (r.status_code, len(after_sale)))

    # Errores controlados.
    r = waste(client, iid, 10, "motivo-inexistente")
    check("Motivo inválido -> 422", r.status_code == 422, f"{r.status_code} {body(r)}")

    r = client.post("/api/waste/", json={
        "ingredient_id": "no-es-un-id", "quantity": 10, "unit_base": "g", "reason": "other",
    })
    check("ID inválido -> 400", r.status_code == 400, f"{r.status_code} {body(r)}")

    stock_before = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    r = waste(client, iid, stock_before + 1, "other")
    check("Stock insuficiente -> 409 sin cambios", r.status_code == 409 and client.get(f"/api/ingredients/{iid}").json()["quantity"] == stock_before, f"{r.status_code} {body(r)}")

    # El endpoint genérico sigue como estaba.
    iid2 = ingredient(client, "WASTE-TEST-GENERICO", 100)
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid2,
        "movement_type": "waste",
        "quantity": 10,
        "unit_base": "g",
    })
    check("Endpoint genérico sigue aceptando waste", r.status_code == 201, f"{r.status_code} {body(r)}")

    # Documentación y limpieza.
    schema = client.get("/openapi.json").json()
    check("Swagger documenta /api/waste/", "/api/waste/" in schema["paths"], sorted(schema["paths"]))

    ids_to_deactivate = [iid, iid2]
    for doc in client.get("/api/ingredients/").json():
        if doc["name"].startswith("WASTE-TEST-"):
            ids_to_deactivate.append(doc["id"])
    for test_id in set(ids_to_deactivate):
        client.delete(f"/api/ingredients/{test_id}")
    off = [client.get(f"/api/ingredients/{test_id}").json()["active"] for test_id in set(ids_to_deactivate)]
    check("Limpieza: ingredientes desactivados", off and all(v is False for v in off), off)

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
