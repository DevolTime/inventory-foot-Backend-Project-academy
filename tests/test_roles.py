import json
import os
import sys
import time
import uuid
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pymongo import MongoClient

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
load_dotenv(Path(PROJECT) / ".env")

from auth_helper import auth_headers  # noqa: E402

sync_db = MongoClient(
    os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000
)[os.getenv("DATABASE_NAME")]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
results = []
user_ids = []
ingredient_id = None
recipe_id = None
PASSWORD = "RolesTest123!"


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def brief(response, limit=200):
    try:
        return json.dumps(response.json(), ensure_ascii=False, default=str)[:limit]
    except Exception:
        return response.text[:limit]


def login(client, username):
    r = client.post("/api/auth/login", json={
        "username": username, "password": PASSWORD,
    })
    assert r.status_code == 200, brief(r)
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

    users = {}
    for role in ("cajero", "mesero", "staff"):
        username = f"role_{role}_{SUFIX}"
        r = admin.post("/api/auth/register", json={
            "username": username,
            "password": PASSWORD,
            "role": role,
        })
        check(f"Admin crea usuario {role}", r.status_code == 201, brief(r))
        if r.status_code == 201:
            users[role] = (username, r.json()["id"])
            user_ids.append(r.json()["id"])

    r = admin.post("/api/ingredients/", json={
        "name": f"ROLES-G-{SUFIX}", "category": "Pruebas", "quantity": 1000,
        "unit": "g", "minimum_stock": 0,
    })
    ingredient_id = r.json()["id"]
    r = admin.post("/api/recipes/", json={
        "name": f"ROLES-PLATO-{SUFIX}", "price": 5,
        "ingredients": [
            {"ingredient_id": ingredient_id, "quantity": 100, "unit": "g"}
        ],
    })
    recipe_id = r.json()["id"]

    clients = {}
    for role, (username, _) in users.items():
        headers = login(admin, username)
        clients[role] = httpx.Client(
            base_url=BASE, timeout=20, headers=headers
        )

    for role in ("cajero", "mesero"):
        c = clients[role]
        r = c.post("/api/sales/", json={
            "recipe_id": recipe_id, "quantity": 1,
        })
        check(f"{role} puede vender", r.status_code == 201, brief(r))
        r = c.get("/api/recipes/")
        check(f"{role} puede ver recetas", r.status_code == 200, brief(r))

    r = clients["cajero"].get("/api/sales/")
    check("Cajero puede ver ventas", r.status_code == 200, brief(r))
    r = clients["mesero"].get("/api/sales/")
    check("Mesero NO puede ver ventas", r.status_code == 403, brief(r))

    denied = [
        ("cajero", "post", "/api/ingredients/", {
            "name": f"ROLES-DENIED-{SUFIX}", "category": "Pruebas",
            "quantity": 0, "unit": "g", "minimum_stock": 0,
        }),
        ("mesero", "post", "/api/ingredients/", {
            "name": f"ROLES-DENIED-{SUFIX}", "category": "Pruebas",
            "quantity": 0, "unit": "g", "minimum_stock": 0,
        }),
        ("cajero", "put", f"/api/recipes/{recipe_id}", {"price": 9}),
        ("mesero", "put", f"/api/recipes/{recipe_id}", {"price": 9}),
        ("cajero", "delete", f"/api/recipes/{recipe_id}", None),
        ("mesero", "delete", f"/api/recipes/{recipe_id}", None),
        ("cajero", "post", "/api/suppliers/", {
            "name": f"ROLES-DENIED-{SUFIX}",
        }),
        ("mesero", "post", "/api/purchases/", {
            "supplier_id": "000000000000000000000000",
            "items": [{
                "ingredient_id": ingredient_id, "quantity": 10,
                "unit": "g", "unit_cost": 1.0,
            }],
        }),
        ("cajero", "post", "/api/inventory-movements/", {
            "ingredient_id": ingredient_id, "movement_type": "adjustment",
            "quantity": 1, "unit_base": "g", "direction": "in",
        }),
        ("mesero", "post", "/api/waste/", {
            "ingredient_id": ingredient_id, "reason": "damaged",
            "quantity": 1, "unit_base": "g",
        }),
        ("cajero", "post", "/api/auth/register", {
            "username": f"role_denied_{SUFIX}",
            "password": PASSWORD, "role": "admin",
        }),
    ]
    for role, method, path, payload in denied:
        c = clients[role]
        r = getattr(c, method)(path, json=payload) if payload else getattr(c, method)(path)
        check(
            f"{role} bloqueado en {method.upper()} {path.split('/')[2]}",
            r.status_code == 403,
            brief(r),
        )

    r = clients["staff"].post("/api/ingredients/", json={
        "name": f"ROLES-STAFF-{SUFIX}", "category": "Pruebas",
        "quantity": 0, "unit": "g", "minimum_stock": 0,
    })
    check("Staff conserva acceso amplio", r.status_code == 200, brief(r))
    if r.status_code == 200:
        sync_db["ingredients"].update_one(
            {"_id": __import__("bson").ObjectId(r.json()["id"])},
            {"$set": {"active": False}},
        )

    for c in clients.values():
        c.close()

    admin.delete(f"/api/recipes/{recipe_id}")
    admin.delete(f"/api/ingredients/{ingredient_id}")
    for uid in user_ids:
        sync_db["users"].update_one(
            {"_id": __import__("bson").ObjectId(uid)},
            {"$set": {"active": False}},
        )
    active_users = [
        u["username"] for u in sync_db["users"].find(
            {"_id": {"$in": [__import__("bson").ObjectId(u) for u in user_ids]},
             "active": True}
        )
    ]
    check("Limpieza: usuarios de prueba desactivados", active_users == [], active_users)

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
