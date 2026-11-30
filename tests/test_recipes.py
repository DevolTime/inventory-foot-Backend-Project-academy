from pathlib import Path
import json
import sys
import time
import uuid

import httpx

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from auth_helper import auth_headers  # noqa: E402

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=230):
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
    return r.json()["id"]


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

    i_g = ingredient(client, f"REC-TEST-G-{SUFIX}", 1000, "g")
    i_ml = ingredient(client, f"REC-TEST-ML-{SUFIX}", 1000, "ml")
    i_unit = ingredient(client, f"REC-TEST-U-{SUFIX}", 100, "unit")
    ingredient_ids = [i_g, i_ml, i_unit]

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-PLATO-{SUFIX}",
        "price": 12.5,
        "ingredients": [
            {"ingredient_id": i_g, "quantity": 0.2, "unit": "kg"},
            {"ingredient_id": i_ml, "quantity": 500, "unit": "ml"},
        ],
    })
    check(
        "POST receta -> 201 activa",
        r.status_code == 201 and r.json().get("active") is True,
        brief(r),
    )
    rid = r.json()["id"]
    items = r.json()["ingredients"]
    check(
        "kg convertido a g y nombre guardado",
        len(items) == 2
        and items[0]["quantity_base"] == 200
        and items[0]["unit_base"] == "g"
        and items[0]["ingredient_name"] == f"REC-TEST-G-{SUFIX}",
        items,
    )
    check(
        "ml queda en ml",
        items[1]["quantity_base"] == 500 and items[1]["unit_base"] == "ml",
        items[1],
    )

    r = client.get("/api/recipes/")
    check(
        "GET recetas incluye la creada",
        any(x["id"] == rid for x in r.json()),
        len(r.json()),
    )
    r = client.get(f"/api/recipes/{rid}")
    check(
        "GET receta por id",
        r.status_code == 200 and r.json()["price"] == 12.5,
        brief(r),
    )
    r = client.get("/api/recipes/", params={"active_only": "false"})
    check(
        "active_only=false funciona",
        any(x["id"] == rid for x in r.json()),
        len(r.json()),
    )

    r = client.put(f"/api/recipes/{rid}", json={
        "name": f"REC-TEST-NOMBRE-{SUFIX}",
        "price": 13.75,
    })
    check(
        "PUT cambia nombre y precio",
        r.status_code == 200
        and r.json()["price"] == 13.75
        and r.json()["name"] == f"REC-TEST-NOMBRE-{SUFIX}",
        brief(r),
    )

    r = client.put(f"/api/recipes/{rid}", json={
        "ingredients": [
            {"ingredient_id": i_unit, "quantity": 2, "unit": "unit"}
        ]
    })
    check(
        "PUT reemplaza ingredientes",
        r.status_code == 200
        and len(r.json()["ingredients"]) == 1
        and r.json()["ingredients"][0]["quantity_base"] == 2
        and r.json()["ingredients"][0]["unit_base"] == "unit",
        brief(r),
    )

    r = client.put(f"/api/recipes/{rid}", json={})
    check("PUT sin campos -> 400", r.status_code == 400, brief(r))
    r = client.put(f"/api/recipes/{rid}", json={"price": 0})
    check("Precio 0 -> 422", r.status_code == 422, brief(r))
    r = client.put(f"/api/recipes/{rid}", json={"ingredients": []})
    check("Ingredientes vacíos -> 422", r.status_code == 422, brief(r))
    r = client.put("/api/recipes/000000000000000000000000", json={"price": 5})
    check("PUT id inexistente -> 404", r.status_code == 404, brief(r))
    r = client.put("/api/recipes/no-es-un-id", json={"price": 5})
    check("PUT id inválido -> 400", r.status_code == 400, brief(r))

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-DUP-{SUFIX}",
        "price": 10,
        "ingredients": [
            {"ingredient_id": i_g, "quantity": 100, "unit": "g"},
            {"ingredient_id": i_g, "quantity": 200, "unit": "g"},
        ],
    })
    check("Ingrediente duplicado -> 422", r.status_code == 422, brief(r))

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-UNIT-{SUFIX}",
        "price": 10,
        "ingredients": [
            {"ingredient_id": i_ml, "quantity": 1, "unit": "kg"}
        ],
    })
    check("Unidad incompatible -> 422", r.status_code == 422, brief(r))

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-CERO-{SUFIX}",
        "price": 10,
        "ingredients": [
            {"ingredient_id": i_g, "quantity": 0, "unit": "g"}
        ],
    })
    check("Cantidad 0 -> 422", r.status_code == 422, brief(r))

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-ID-{SUFIX}",
        "price": 10,
        "ingredients": [
            {"ingredient_id": "no-es-un-id", "quantity": 1, "unit": "g"}
        ],
    })
    check("ID inválido en ingrediente -> 400", r.status_code == 400, brief(r))

    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-404-{SUFIX}",
        "price": 10,
        "ingredients": [
            {
                "ingredient_id": "000000000000000000000000",
                "quantity": 1,
                "unit": "g",
            }
        ],
    })
    check("Ingrediente inexistente -> 404", r.status_code == 404, brief(r))

    r = client.delete(f"/api/ingredients/{i_ml}")
    r = client.post("/api/recipes/", json={
        "name": f"REC-TEST-INACT-{SUFIX}",
        "price": 10,
        "ingredients": [
            {"ingredient_id": i_ml, "quantity": 1, "unit": "ml"}
        ],
    })
    check("Ingrediente inactivo -> 409", r.status_code == 409, brief(r))

    with httpx.Client(base_url=BASE, timeout=10) as anon:
        r = anon.get("/api/recipes/")
    check("Sin token -> 401", r.status_code == 401, brief(r))

    r = client.delete(f"/api/recipes/{rid}")
    check(
        "DELETE desactiva la receta",
        r.status_code == 200 and r.json()["recipe"]["active"] is False,
        brief(r),
    )
    r = client.get("/api/recipes/")
    check(
        "Lista activos ya no incluye la receta",
        not any(x["id"] == rid for x in r.json()),
        len(r.json()),
    )
    r = client.get(f"/api/recipes/{rid}")
    check(
        "GET por id sigue disponible",
        r.status_code == 200 and r.json()["active"] is False,
        brief(r),
    )
    r = client.get("/api/recipes/", params={"active_only": "false"})
    check(
        "active_only=false sigue incluyéndola",
        any(x["id"] == rid for x in r.json()),
        len(r.json()),
    )

    for iid in ingredient_ids:
        client.delete(f"/api/ingredients/{iid}")
    inactive = [
        client.get(f"/api/ingredients/{iid}").json()["active"]
        for iid in ingredient_ids
    ]
    check("Limpieza: ingredientes desactivados, no borrados",
          inactive == [False, False, False], inactive)

passed = sum(1 for state in results if state == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
