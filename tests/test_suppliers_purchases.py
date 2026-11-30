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
suppliers = []
ingredients = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append((state, name, detail))
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=230):
    try:
        return json.dumps(response.json(), ensure_ascii=False, default=str)[:limit]
    except Exception:
        return response.text[:limit]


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

    # --- Proveedores ---
    r = client.post("/api/suppliers/", json={
        "name": "PROV-TEST-PRINCIPAL",
        "contact_name": "Ana",
        "phone": "600000001",
        "email": "ana@test.local",
        "address": "Calle 1",
    })
    check("POST proveedor -> 201", r.status_code == 201 and r.json().get("active") is True, brief(r))
    supplier_id = r.json()["id"]
    suppliers.append(supplier_id)

    r = client.post("/api/suppliers/", json={"name": "PROV-TEST-INACTIVO"})
    inactive_supplier_id = r.json()["id"]
    suppliers.append(inactive_supplier_id)
    client.delete(f"/api/suppliers/{inactive_supplier_id}")

    r = client.get("/api/suppliers/")
    names = [s["name"] for s in r.json()]
    check("GET proveedores activos incluye principal y excluye inactivo",
          r.status_code == 200 and "PROV-TEST-PRINCIPAL" in names
          and "PROV-TEST-INACTIVO" not in names, json.dumps(names, ensure_ascii=False))

    r = client.get(f"/api/suppliers/{supplier_id}")
    check("GET proveedor por id", r.status_code == 200 and r.json()["name"] == "PROV-TEST-PRINCIPAL", brief(r, 150))

    r = client.put(f"/api/suppliers/{supplier_id}", json={"phone": "600000002"})
    check("PUT proveedor actualiza teléfono", r.status_code == 200 and r.json()["phone"] == "600000002", brief(r, 150))

    # --- Ingredientes de prueba ---
    def make_ingredient(name, quantity, unit):
        r = client.post("/api/ingredients/", json={
            "name": name, "category": "Pruebas", "quantity": quantity,
            "unit": unit, "minimum_stock": 0,
        })
        check(f"POST ingrediente {name}", r.status_code == 200, brief(r, 160))
        iid = r.json()["id"]
        ingredients.append(iid)
        return iid

    kg_id = make_ingredient("COMPRA-TEST-KG", 0, "kg")
    ml_id = make_ingredient("COMPRA-TEST-ML", 0, "ml")
    other_ml_id = make_ingredient("COMPRA-TEST-L", 0, "l")
    inactive_ing_id = make_ingredient("COMPRA-TEST-INACTIVO", 0, "g")
    client.delete(f"/api/ingredients/{inactive_ing_id}")

    # --- Compra válida con 2 ítems ---
    payload = {
        "supplier_id": supplier_id,
        "items": [
            {"ingredient_id": kg_id, "quantity": 2, "unit": "kg", "unit_cost": 3.5},
            {"ingredient_id": ml_id, "quantity": 500, "unit": "ml", "unit_cost": 0.2},
        ],
        "notes": "Compra de prueba",
    }
    r = client.post("/api/purchases/", json=payload)
    ok = (r.status_code == 201
          and r.json().get("status") == "completed"
          and r.json().get("total_cost") == 7100
          and [i["quantity_base"] for i in r.json().get("items", [])] == [2000, 500])
    check("POST compra 2kg + 500ml -> total 7100 y completed", ok, brief(r, 300))
    purchase_id = r.json()["id"] if r.status_code == 201 else None

    check("Stock KG ahora 2000 g",
          client.get(f"/api/ingredients/{kg_id}").json().get("quantity") == 2000)
    check("Stock ML ahora 500 ml",
          client.get(f"/api/ingredients/{ml_id}").json().get("quantity") == 500)

    if purchase_id:
        for iid, expected_qty, expected_unit in ((kg_id, 2000, "g"), (ml_id, 500, "ml")):
            r = client.get("/api/inventory-movements/", params={
                "ingredient_id": iid, "movement_type": "purchase"})
            ms = r.json()
            ok = (len(ms) == 1 and ms[0]["quantity"] == expected_qty
                  and ms[0]["unit_base"] == expected_unit
                  and ms[0]["balance_after"] == expected_qty
                  and ms[0]["source_document"]["id"] == purchase_id)
            check(f"Movimiento purchase de {expected_qty} {expected_unit} con source_document",
                  ok, json.dumps(ms, ensure_ascii=False, default=str)[:240])

        r = client.get(f"/api/purchases/{purchase_id}")
        check("GET compra por id", r.status_code == 200 and r.json()["supplier_name"] == "PROV-TEST-PRINCIPAL", brief(r, 180))

        r = client.get("/api/purchases/", params={"supplier_id": supplier_id})
        check("GET compras filtradas por proveedor",
              r.status_code == 200 and any(p["id"] == purchase_id for p in r.json()),
              f"{len(r.json())} compras")

    # --- Errores controlados ---
    purchases_before = len(client.get("/api/purchases/").json())

    r = client.post("/api/purchases/", json={
        "supplier_id": "000000000000000000000000",
        "items": [{"ingredient_id": kg_id, "quantity": 1, "unit": "g", "unit_cost": 1}],
    })
    check("Proveedor inexistente -> 404", r.status_code == 404, brief(r, 120))

    r = client.post("/api/purchases/", json={
        "supplier_id": inactive_supplier_id,
        "items": [{"ingredient_id": kg_id, "quantity": 1, "unit": "g", "unit_cost": 1}],
    })
    check("Proveedor inactivo -> 409", r.status_code == 409, brief(r, 120))

    r = client.post("/api/purchases/", json={
        "supplier_id": "no-es-un-id",
        "items": [{"ingredient_id": kg_id, "quantity": 1, "unit": "g", "unit_cost": 1}],
    })
    check("ID de proveedor inválido -> 400", r.status_code == 400, brief(r, 120))

    r = client.post("/api/purchases/", json={
        "supplier_id": supplier_id,
        "items": [{"ingredient_id": "000000000000000000000000", "quantity": 1, "unit": "g", "unit_cost": 1}],
    })
    check("Ingrediente inexistente -> 404", r.status_code == 404, brief(r, 150))

    r = client.post("/api/purchases/", json={
        "supplier_id": supplier_id,
        "items": [{"ingredient_id": kg_id, "quantity": 1, "unit": "l", "unit_cost": 1}],
    })
    check("Unidad incompatible (l sobre g) -> 422", r.status_code == 422, brief(r, 150))

    r = client.post("/api/purchases/", json={
        "supplier_id": supplier_id,
        "items": [{"ingredient_id": inactive_ing_id, "quantity": 1, "unit": "g", "unit_cost": 1}],
    })
    check("Ingrediente inactivo -> 409", r.status_code == 409, brief(r, 150))

    r = client.post("/api/purchases/", json={
        "supplier_id": supplier_id,
        "items": [
            {"ingredient_id": kg_id, "quantity": 1, "unit": "g", "unit_cost": 1},
            {"ingredient_id": kg_id, "quantity": 2, "unit": "g", "unit_cost": 1},
        ],
    })
    check("Ítem duplicado -> 422", r.status_code == 422, brief(r, 150))

    check("Ninguna compra inválida se registró",
          len(client.get("/api/purchases/").json()) == purchases_before,
          f"{purchases_before} -> {len(client.get('/api/purchases/').json())}")
    check("Stock no cambió con compras inválidas",
          client.get(f"/api/ingredients/{kg_id}").json()["quantity"] == 2000)

    # Swagger
    paths = client.get("/openapi.json").json()["paths"]
    expected = ["/api/suppliers/", "/api/suppliers/{supplier_id}",
                "/api/purchases/", "/api/purchases/{purchase_id}"]
    check("Swagger documenta las rutas nuevas", all(p in paths for p in expected),
          json.dumps([p for p in sorted(paths) if "supplier" in p or "purchase" in p]))

    # --- Limpieza: desactivar, no borrar ---
    for iid in ingredients:
        client.delete(f"/api/ingredients/{iid}")
    for sid in suppliers:
        client.delete(f"/api/suppliers/{sid}")

    active_names = [d["name"] for d in client.get("/api/ingredients/").json()]
    check("Limpieza ingredientes", not any(n.startswith("COMPRA-TEST") for n in active_names),
          json.dumps(active_names, ensure_ascii=False))
    active_suppliers = [d["name"] for d in client.get("/api/suppliers/").json()]
    check("Limpieza proveedores", not any(n.startswith("PROV-TEST") for n in active_suppliers),
          json.dumps(active_suppliers, ensure_ascii=False))

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
