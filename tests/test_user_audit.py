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

from auth_helper import auth_headers

load_dotenv(Path(PROJECT) / ".env")
sync_db = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000)[
    os.getenv("DATABASE_NAME")
]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
STAFF = f"audit_staff_{SUFIX}"
results = []


def check(name, condition, detail=""):
    state = "PASS" if condition else "FAIL"
    results.append(state)
    line = f"[{state}] {name}"
    if detail:
        line += f" -> {detail}"
    print(line)


def body(response):
    try:
        return response.json()
    except Exception:
        return response.text[:200]


def movements(client, iid, headers, **params):
    return client.get(
        "/api/inventory-movements/",
        headers=headers,
        params={"ingredient_id": iid, **params},
    ).json()


with httpx.Client(base_url=BASE, timeout=20) as client:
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

    admin_headers = auth_headers()
    me = client.get("/api/auth/me", headers=admin_headers)
    admin_id = me.json()["id"]
    check("Admin autenticado", me.status_code == 200 and admin_id, admin_id)

    # Staff creado por el admin.
    r = client.post(
        "/api/auth/register",
        headers=admin_headers,
        json={
            "username": STAFF,
            "password": "StaffPass123!",
            "email": f"{STAFF}@example.com",
            "role": "staff",
        },
    )
    check("Admin crea staff de auditoría", r.status_code == 201, body(r))
    r = client.post(
        "/api/auth/login",
        json={"username": STAFF, "password": "StaffPass123!"},
    )
    staff_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    staff_id = client.get("/api/auth/me", headers=staff_headers).json()["id"]
    check("Staff autenticado", staff_id and staff_id != admin_id, staff_id)

    # Ingrediente creado por admin: movimiento inicial queda a su nombre.
    name = f"AUDIT-TEST-{SUFIX}"
    r = client.post(
        "/api/ingredients/",
        headers=admin_headers,
        json={
            "name": name,
            "category": "Pruebas",
            "quantity": 1000,
            "unit": "g",
            "minimum_stock": 0,
        },
    )
    check("Admin crea ingrediente", r.status_code == 200, body(r))
    iid = r.json()["id"]
    movs = movements(client, iid, admin_headers)
    check(
        "Creación de ingrediente queda a nombre del admin",
        len(movs) == 1
        and movs[0]["user_id"] == admin_id
        and movs[0]["source_document"]["type"] == "ingredient_creation",
        [(m["source_document"]["type"], m["user_id"]) for m in movs],
    )

    # Edición hecha por staff: el ajuste queda a nombre del staff.
    r = client.put(
        f"/api/ingredients/{iid}",
        headers=staff_headers,
        json={"quantity": 2000, "unit": "g"},
    )
    check("Staff edita ingrediente", r.status_code == 200, body(r))
    movs = movements(client, iid, staff_headers)
    adjustment = [
        m for m in movs
        if (m.get("source_document") or {}).get("type") == "ingredient_update"
    ]
    check(
        "Ajuste por edición queda a nombre del staff",
        len(adjustment) == 1 and adjustment[0]["user_id"] == staff_id,
        [(m["source_document"]["type"], m["user_id"]) for m in movs],
    )

    # Intento de suplantación: el cuerpo manda otro user_id, debe ignorarse.
    r = client.post(
        "/api/inventory-movements/",
        headers=staff_headers,
        json={
            "ingredient_id": iid,
            "movement_type": "adjustment",
            "quantity": 100,
            "unit_base": "g",
            "direction": "in",
            "user_id": admin_id,
            "notes": "Intento de suplantación",
        },
    )
    ok = r.status_code == 201 and r.json()["user_id"] == staff_id
    check("user_id del cuerpo no suplanta al usuario del token", ok, body(r))

    # Compra hecha por staff: compra y movimientos con su id.
    r = client.post(
        "/api/suppliers/",
        headers=staff_headers,
        json={
            "name": f"AUDIT-PROV-{SUFIX}",
            "contact_name": "Ana",
            "phone": "600000099",
            "email": f"audit{SUFIX}@example.com",
            "address": "Calle 9",
        },
    )
    sid = r.json()["id"]
    r = client.post(
        "/api/purchases/",
        headers=staff_headers,
        json={
            "supplier_id": sid,
            "items": [
                {"ingredient_id": iid, "quantity": 100, "unit": "g", "unit_cost": 1.0}
            ],
        },
    )
    ok = r.status_code == 201 and r.json()["user_id"] == staff_id
    check("Compra guarda el usuario que la registró", ok, body(r))
    purchase_movs = [
        m for m in movements(client, iid, staff_headers)
        if (m.get("source_document") or {}).get("type") == "purchase"
    ]
    check(
        "Movimientos de compra quedan a nombre del staff",
        len(purchase_movs) == 1 and purchase_movs[0]["user_id"] == staff_id,
        [(m["source_document"]["type"], m["user_id"]) for m in purchase_movs],
    )

    # Merma hecha por admin.
    r = client.post(
        "/api/waste/",
        headers=admin_headers,
        json={
            "ingredient_id": iid,
            "quantity": 100,
            "unit_base": "g",
            "reason": "expired",
        },
    )
    ok = r.status_code == 201 and r.json()["user_id"] == admin_id
    check("Merma guarda el usuario que la registró", ok, body(r))
    wastes = client.get(
        "/api/waste/", headers=admin_headers, params={"ingredient_id": iid}
    ).json()
    check(
        "Listado de mermas queda a nombre del admin",
        len(wastes) == 1 and wastes[0]["user_id"] == admin_id,
        [(w["movement_type"], w["user_id"]) for w in wastes],
    )

    # Filtros por usuario.
    admin_movs = client.get(
        "/api/inventory-movements/",
        headers=admin_headers,
        params={"user_id": admin_id, "limit": 500},
    ).json()
    staff_movs = client.get(
        "/api/inventory-movements/",
        headers=admin_headers,
        params={"user_id": staff_id, "limit": 500},
    ).json()
    check(
        "Filtro user_id solo devuelve movimientos de ese usuario",
        bool(admin_movs)
        and bool(staff_movs)
        and all(m["user_id"] == admin_id for m in admin_movs)
        and all(m["user_id"] == staff_id for m in staff_movs),
        f"admin={len(admin_movs)} staff={len(staff_movs)}",
    )
    waste_admin = client.get(
        "/api/waste/", headers=admin_headers, params={"user_id": admin_id}
    ).json()
    check(
        "Filtro user_id también funciona en mermas",
        bool(waste_admin) and all(w["user_id"] == admin_id for w in waste_admin),
        len(waste_admin),
    )

    all_movs = movements(client, iid, admin_headers)
    check(
        "Ningún movimiento guardó un user_id inventado",
        all(m["user_id"] in (admin_id, staff_id) for m in all_movs),
        [m["user_id"] for m in all_movs],
    )

    # Limpieza: desactivar, nunca borrar.
    client.delete(f"/api/ingredients/{iid}", headers=admin_headers)
    client.delete(f"/api/suppliers/{sid}", headers=admin_headers)
    sync_db["users"].update_one(
        {"username": STAFF}, {"$set": {"active": False}}
    )
    staff_doc = sync_db["users"].find_one({"username": STAFF})
    ingredient_doc = client.get(
        f"/api/ingredients/{iid}", headers=admin_headers
    ).json()
    supplier_doc = client.get(
        f"/api/suppliers/{sid}", headers=admin_headers
    ).json()
    check(
        "Limpieza: todo desactivado, nada borrado",
        staff_doc is not None
        and staff_doc["active"] is False
        and ingredient_doc.get("active") is False
        and supplier_doc.get("active") is False,
        {
            "staff": staff_doc["active"] if staff_doc else None,
            "ingrediente": ingredient_doc.get("active"),
            "proveedor": supplier_doc.get("active"),
        },
    )

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
