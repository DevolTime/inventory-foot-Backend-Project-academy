from pathlib import Path
import sys
import time
import json

import httpx

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app.core.units import convert_to_base, get_dimension  # noqa: E402
from auth_helper import auth_headers  # noqa: E402

BASE = "http://127.0.0.1:8000"
results = []
created_ids = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append((state, name, detail))
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response):
    try:
        body = response.json()
    except Exception:
        return response.text[:200]
    if isinstance(body, dict):
        keep = {k: body.get(k) for k in ("id", "name", "quantity", "unit",
                                          "minimum_stock", "active", "detail")
                if k in body}
        return json.dumps(keep, ensure_ascii=False, default=str)
    return json.dumps(body, ensure_ascii=False, default=str)[:300]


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

    check("Servidor disponible en 127.0.0.1:8000", ready)
    if not ready:
        sys.exit(1)

    r = client.get("/")
    check("GET /", r.status_code == 200 and "message" in r.json(), brief(r))

    r = client.get("/api/health")
    check("GET /api/health", r.status_code == 200, brief(r))

    # --- Conversiones puras (core/units.py) ---
    v = convert_to_base(1.2345, "kg")
    check("1.2345 kg -> 1235 g (ROUND_HALF_UP)", v == 1235, str(v))

    v = convert_to_base(0.0005, "kg")
    check("0.0005 kg -> 1 g (antes daba 0)", v == 1, str(v))

    v = convert_to_base(2, "l")
    check("2 l -> 2000 ml", v == 2000, str(v))

    check("get_dimension('kg') == 'weight'",
          get_dimension("kg") == "weight", get_dimension("kg"))

    # --- Creación ---
    payload_kg = {
        "name": "PRUEBA-AUDITORIA-KG",
        "category": "Pruebas",
        "quantity": 5,
        "unit": "kg",
        "minimum_stock": 10,
    }
    r = client.post("/api/ingredients/", json=payload_kg)
    ok = (r.status_code == 200 and r.json().get("quantity") == 5000
          and r.json().get("unit") == "g"
          and r.json().get("minimum_stock") == 10)
    check("POST 5 kg -> 5000 g y minimum_stock guardado", ok, brief(r))
    if r.status_code == 200:
        created_ids.append(r.json()["id"])
        kg_id = r.json()["id"]

    payload_l = {
        "name": "PRUEBA-AUDITORIA-L",
        "category": "Pruebas",
        "quantity": 2,
        "unit": "l",
    }
    r = client.post("/api/ingredients/", json=payload_l)
    ok = r.status_code == 200 and r.json().get("quantity") == 2000 and r.json().get("unit") == "ml"
    check("POST 2 l -> 2000 ml", ok, brief(r))
    if r.status_code == 200:
        created_ids.append(r.json()["id"])

    payload_zero = {
        "name": "PRUEBA-AUDITORIA-CERO",
        "category": "Pruebas",
        "quantity": 0,
        "unit": "kg",
    }
    r = client.post("/api/ingredients/", json=payload_zero)
    ok = r.status_code == 200 and r.json().get("quantity") == 0
    check("POST quantity=0 permitido (agotado)", ok, brief(r))
    if r.status_code == 200:
        created_ids.append(r.json()["id"])

    # --- Actualización ---
    r = client.put(f"/api/ingredients/{kg_id}", json={"quantity": 2, "unit": "kg"})
    ok = r.status_code == 200 and r.json().get("quantity") == 2000 and r.json().get("unit") == "g"
    check("PUT quantity=2 unit=kg sobre ingrediente en g", ok, brief(r))

    r = client.put(f"/api/ingredients/{kg_id}", json={"quantity": 2, "unit": "l"})
    check("PUT unit=l sobre ingrediente en g -> 422", r.status_code == 422, brief(r))

    r = client.put(f"/api/ingredients/{kg_id}", json={"quantity": 0})
    check("PUT quantity=0 permitido", r.status_code == 200 and r.json().get("quantity") == 0, brief(r))

    r = client.put("/api/ingredients/no-es-un-id", json={"quantity": 1})
    check("PUT id inválido -> 400", r.status_code == 400, brief(r))

    r = client.put("/api/ingredients/000000000000000000000000", json={"quantity": 1})
    check("PUT id inexistente -> 404", r.status_code == 404, brief(r))

    r = client.put(f"/api/ingredients/{kg_id}", json={})
    check("PUT sin campos -> 400", r.status_code == 400, brief(r))

    # --- Listado y filtro de activos ---
    # La prueba crea y desactiva su propio ingrediente para no depender de
    # datos manuales que puedan existir en la base de datos.
    r = client.post("/api/ingredients/", json={
        "name": "PRUEBA-AUDITORIA-INACTIVO",
        "category": "Pruebas",
        "quantity": 1,
        "unit": "g",
        "minimum_stock": 0,
    })
    inactive_id = r.json()["id"] if r.status_code == 200 else None
    if inactive_id:
        client.delete(f"/api/ingredients/{inactive_id}")

    r = client.get("/api/ingredients/")
    names = [d.get("name") for d in r.json()] if r.status_code == 200 else []
    check("GET / solo activos (sin inactivo)",
          r.status_code == 200 and "PRUEBA-AUDITORIA-INACTIVO" not in names,
          json.dumps(names, ensure_ascii=False))

    # --- Limpieza de los documentos creados por la prueba ---
    for ingredient_id in created_ids:
        client.delete(f"/api/ingredients/{ingredient_id}")

    r = client.get("/api/ingredients/")
    names_after = [d.get("name") for d in r.json()] if r.status_code == 200 else []
    check("Limpieza: test docs desactivados",
          not any(n.startswith("PRUEBA-AUDITORIA") for n in names_after),
          json.dumps(names_after, ensure_ascii=False))

    if inactive_id:
        r = client.get(f"/api/ingredients/{inactive_id}")
        check("Historial conservado: inactivo consultable",
              r.status_code == 200 and r.json().get("active") is False,
              brief(r))

passed = sum(1 for s, _, _ in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
