"""Reactivación de recetas: solo admin, sin borrado permanente."""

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
recipe_id = None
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


def login(client, username):
    r = client.post(
        "/api/auth/login",
        json={"username": username, "password": PASSWORD},
    )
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

    r = admin.post("/api/ingredients/", json={
        "name": f"REACT-REC-G-{SUFIX}",
        "category": "Pruebas",
        "quantity": 1000,
        "unit": "g",
        "minimum_stock": 0,
    })
    check("Admin crea ingrediente", r.status_code in (200, 201), brief(r))
    ingredient_id = r.json()["id"]

    r = admin.post("/api/recipes/", json={
        "name": f"REACT-REC-{SUFIX}",
        "price": 12,
        "ingredients": [
            {"ingredient_id": ingredient_id, "quantity": 100, "unit": "g"}
        ],
    })
    check("Admin crea receta", r.status_code == 201, brief(r))
    recipe_id = r.json()["id"]

    r = admin.delete(f"/api/recipes/{recipe_id}")
    check(
        "Admin desactiva receta",
        r.status_code == 200 and r.json()["recipe"]["active"] is False,
        brief(r),
    )

    r = admin.get("/api/recipes/")
    check(
        "La receta inactiva no aparece en la lista activa",
        not any(x["id"] == recipe_id for x in r.json()),
        len(r.json()),
    )

    r = admin.patch(f"/api/recipes/{recipe_id}/active", json={"active": True})
    check(
        "Admin reactiva receta",
        r.status_code == 200 and r.json()["active"] is True,
        brief(r),
    )
    check(
        "Reactivar no cambia el precio",
        r.status_code == 200 and r.json()["price"] == 12,
        brief(r),
    )

    r = admin.get("/api/recipes/")
    check(
        "La receta reactivada vuelve a la lista activa",
        any(x["id"] == recipe_id for x in r.json()),
        len(r.json()),
    )

    r = admin.patch(f"/api/recipes/{recipe_id}/active", json={"active": False})
    check(
        "Admin vuelve a desactivar con PATCH",
        r.status_code == 200 and r.json()["active"] is False,
        brief(r),
    )

    r = admin.patch(f"/api/recipes/{recipe_id}/active", json={"active": "si"})
    check("Valor active inválido devuelve 422", r.status_code == 422, brief(r))
    r = admin.patch("/api/recipes/no-es-un-id/active", json={"active": True})
    check("ID inválido devuelve 400", r.status_code == 400, brief(r))
    r = admin.patch(
        "/api/recipes/000000000000000000000000/active",
        json={"active": True},
    )
    check("Receta inexistente devuelve 404", r.status_code == 404, brief(r))

    r = admin.post("/api/auth/register", json={
        "username": f"react_staff_{SUFIX}",
        "password": PASSWORD,
        "role": "staff",
    })
    check("Admin crea staff de prueba", r.status_code == 201, brief(r))
    if r.status_code == 201:
        user_id = r.json()["id"]
        headers = login(admin, f"react_staff_{SUFIX}")
        with httpx.Client(base_url=BASE, timeout=20, headers=headers) as staff:
            r = staff.delete(f"/api/recipes/{recipe_id}")
            check("Staff no puede desactivar recetas", r.status_code == 403, brief(r))
            r = staff.patch(
                f"/api/recipes/{recipe_id}/active", json={"active": True}
            )
            check("Staff no puede reactivar recetas", r.status_code == 403, brief(r))
            r = staff.put(f"/api/recipes/{recipe_id}", json={"price": 13})
            check("Staff sigue pudiendo editar recetas", r.status_code == 200, brief(r))

    if recipe_id:
        admin.delete(f"/api/recipes/{recipe_id}")
    if ingredient_id:
        admin.delete(f"/api/ingredients/{ingredient_id}")
    if user_id:
        admin.patch(f"/api/users/{user_id}/active", json={"active": False})

    recipe = admin.get(f"/api/recipes/{recipe_id}").json() if recipe_id else {}
    ingredient = (
        admin.get(f"/api/ingredients/{ingredient_id}").json()
        if ingredient_id
        else {}
    )
    check(
        "Limpieza: receta desactivada, no borrada",
        recipe.get("active") is False,
        recipe.get("active"),
    )
    check(
        "Limpieza: ingrediente desactivado, no borrado",
        ingredient.get("active") is False,
        ingredient.get("active"),
    )

total_pass = results.count("PASS")
total_fail = results.count("FAIL")
print(f"RESUMEN: {total_pass} PASS / {total_fail} FAIL")
sys.exit(1 if total_fail else 0)
