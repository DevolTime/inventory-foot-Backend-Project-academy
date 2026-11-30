from pathlib import Path
import json
import sys
import time
import uuid

import httpx

from auth_helper import auth_headers

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
PASSWORD = "ReactTest123!"
results = []
ingredient_id = None
user_id = None


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=200):
    try:
        payload = response.json()
        if isinstance(payload, dict) and "access_token" in payload:
            payload = {**payload, "access_token": "<redacted>"}
        return json.dumps(payload, ensure_ascii=False, default=str)[:limit]
    except Exception:
        return response.text[:limit]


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

    r = admin.post("/api/ingredients/", json={
        "name": f"REACT-G-{SUFIX}",
        "category": "Pruebas",
        "quantity": 0,
        "unit": "g",
        "minimum_stock": 0,
    })
    check("Admin crea ingrediente", r.status_code in (200, 201), brief(r))
    ingredient_id = r.json()["id"]

    r = admin.delete(f"/api/ingredients/{ingredient_id}")
    check("Admin desactiva ingrediente", r.status_code == 200 and r.json()["ingredient"]["active"] is False, brief(r))

    r = admin.put(f"/api/ingredients/{ingredient_id}", json={"active": True})
    check("Admin reactiva ingrediente", r.status_code == 200 and r.json()["active"] is True, brief(r))
    check(
        "Reactivar no cambia el stock",
        r.status_code == 200 and r.json()["quantity"] == 0,
        brief(r),
    )

    r = admin.post("/api/inventory-movements/", json={
        "ingredient_id": ingredient_id,
        "movement_type": "adjustment",
        "quantity": 10,
        "unit_base": "g",
        "direction": "in",
        "notes": "Comprobación tras reactivación",
    })
    check("Ingrediente reactivado acepta movimientos", r.status_code == 201, brief(r))

    r = admin.get(f"/api/ingredients/{ingredient_id}")
    check("Stock actualizado tras reactivación", r.status_code == 200 and r.json()["quantity"] == 10, brief(r))

    r = admin.delete(f"/api/ingredients/{ingredient_id}")
    check("Admin desactiva de nuevo", r.status_code == 200 and r.json()["ingredient"]["active"] is False, brief(r))

    r = admin.post("/api/inventory-movements/", json={
        "ingredient_id": ingredient_id,
        "movement_type": "adjustment",
        "quantity": 5,
        "unit_base": "g",
        "direction": "in",
    })
    check("Ingrediente inactivo rechaza movimientos", r.status_code == 409, brief(r))

    r = admin.put(f"/api/ingredients/{ingredient_id}", json={"active": "si"})
    check("Valor active inválido devuelve 422", r.status_code == 422, brief(r))
    r = admin.put("/api/ingredients/no-es-un-id", json={"active": True})
    check("ID inválido devuelve 400", r.status_code == 400, brief(r))
    r = admin.put("/api/ingredients/000000000000000000000000", json={"active": True})
    check("Ingrediente inexistente devuelve 404", r.status_code == 404, brief(r))

    r = admin.post("/api/auth/register", json={
        "username": f"react_cajero_{SUFIX}",
        "password": PASSWORD,
        "role": "cajero",
    })
    check("Admin crea cajero de prueba", r.status_code == 201, brief(r))
    if r.status_code == 201:
        user_id = r.json()["id"]
        with httpx.Client(base_url=BASE, timeout=20) as client:
            login = client.post("/api/auth/login", json={
                "username": f"react_cajero_{SUFIX}", "password": PASSWORD,
            })
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        with httpx.Client(base_url=BASE, timeout=20, headers=headers) as cashier:
            r = cashier.put(f"/api/ingredients/{ingredient_id}", json={"active": True})
            check("Cajero no puede reactivar ingredientes", r.status_code == 403, brief(r))

    if user_id:
        admin.patch(f"/api/users/{user_id}/active", json={"active": False})

total_pass = results.count("PASS")
total_fail = results.count("FAIL")
print(f"RESUMEN: {total_pass} PASS / {total_fail} FAIL")
sys.exit(1 if total_fail else 0)
