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

    # Ingrediente de prueba con stock inicial
    r = client.post("/api/ingredients/", json={
        "name": "MOV-TEST-ARROZ",
        "category": "Pruebas",
        "quantity": 5,
        "unit": "kg",
        "minimum_stock": 10,
    })
    check("POST ingrediente 5 kg -> 5000 g", r.status_code == 200 and r.json().get("quantity") == 5000, json.dumps(body(r), ensure_ascii=False))
    iid = r.json()["id"]

    # Movimiento inicial generado automáticamente
    r = client.get("/api/inventory-movements/", params={"ingredient_id": iid})
    ms = r.json()
    initial_ok = (
        r.status_code == 200 and len(ms) == 1
        and ms[0]["movement_type"] == "adjustment"
        and ms[0]["quantity"] == 5000
        and ms[0]["balance_after"] == 5000
        and ms[0]["source_document"]["type"] == "ingredient_creation"
    )
    check("Stock inicial deja 1 movement adjustment +5000", initial_ok, json.dumps(ms, ensure_ascii=False, default=str)[:300])

    # Entrada por compra
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 500,
        "unit_base": "g",
        "notes": "Compra de prueba",
    })
    check("POST purchase +500 -> balance_after 5500", r.status_code == 201 and r.json().get("balance_after") == 5500, json.dumps(body(r), ensure_ascii=False)[:250])

    r = client.get(f"/api/ingredients/{iid}")
    check("Stock del ingrediente ahora 5500", r.status_code == 200 and r.json()["quantity"] == 5500, str(r.json().get("quantity")))

    # Saldo insuficiente
    before = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "sale",
        "quantity": 6000,
        "unit_base": "g",
    })
    after = client.get(f"/api/ingredients/{iid}").json()["quantity"]
    check("POST sale 6000 con stock 5500 -> 409 sin cambios", r.status_code == 409 and before == after == 5500, f"{r.status_code} {body(r)} / stock {after}")

    # Salida válida
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "sale",
        "quantity": 500,
        "unit_base": "g",
    })
    check("POST sale -500 -> balance_after 5000", r.status_code == 201 and r.json().get("quantity") == -500 and r.json().get("balance_after") == 5000, json.dumps(body(r), ensure_ascii=False)[:250])

    # Unidad incompatible
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid,
        "movement_type": "purchase",
        "quantity": 100,
        "unit_base": "ml",
    })
    check("Movimiento en ml sobre ingrediente en g -> 422", r.status_code == 422, json.dumps(body(r), ensure_ascii=False))

    # Ingrediente inactivo
    r2 = client.post("/api/ingredients/", json={
        "name": "MOV-TEST-INACTIVO",
        "category": "Pruebas",
        "quantity": 0,
        "unit": "g",
    })
    iid2 = r2.json()["id"]
    client.delete(f"/api/ingredients/{iid2}")
    r = client.post("/api/inventory-movements/", json={
        "ingredient_id": iid2,
        "movement_type": "purchase",
        "quantity": 100,
        "unit_base": "g",
    })
    check("Movimiento sobre ingrediente inactivo -> 409", r.status_code == 409, json.dumps(body(r), ensure_ascii=False))

    # Ajuste desde PUT
    r = client.put(f"/api/ingredients/{iid}", json={"quantity": 4500})
    check("PUT quantity 4500 -> stock 4500", r.status_code == 200 and r.json()["quantity"] == 4500, str(r.json().get("quantity")))

    r = client.get("/api/inventory-movements/", params={"ingredient_id": iid})
    ms = r.json()
    latest = ms[0] if ms else {}
    check("PUT crea adjustment -500 con balance 4500", latest["movement_type"] == "adjustment" and latest["quantity"] == -500 and latest["balance_after"] == 4500, json.dumps(latest, ensure_ascii=False, default=str)[:250])
    count_with_update = len(ms)

    client.put(f"/api/ingredients/{iid}", json={"quantity": 4500})
    r = client.get("/api/inventory-movements/", params={"ingredient_id": iid})
    check("PUT sin delta no crea movimiento", len(r.json()) == count_with_update, f"{count_with_update} -> {len(r.json())}")

    total = sum(m["quantity"] for m in r.json())
    check("Invariante: suma de movimientos == stock", total == 4500, f"suma={total}, stock=4500")

    r = client.get("/api/inventory-movements/", params={"movement_type": "adjustment"})
    check("Filtro por movement_type funciona", r.status_code == 200 and all(m["movement_type"] == "adjustment" for m in r.json()), f"{len(r.json())} movimientos")

    # Limpieza: desactivar los ingredientes de prueba (movimientos quedan como historial)
    client.delete(f"/api/ingredients/{iid}")
    check("Limpieza: ingrediente de prueba desactivado", client.get(f"/api/ingredients/{iid}").json()["active"] is False)

    # Ingrediente huérfano de la ejecución anterior (falló antes de limpiar)
    leftover = "6b0cc8b6d770a2650deee04f"
    r = client.get(f"/api/ingredients/{leftover}")
    if r.status_code == 200 and r.json().get("active"):
        client.delete(f"/api/ingredients/{leftover}")
    check("Limpieza: ejecución anterior desactivada", client.get(f"/api/ingredients/{leftover}").json()["active"] is False)

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
