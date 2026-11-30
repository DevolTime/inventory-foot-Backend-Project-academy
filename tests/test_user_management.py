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
load_dotenv(Path(PROJECT) / ".env")

from auth_helper import auth_headers  # noqa: E402

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
PASSWORD = "UsersTest123!"
NEW_PASSWORD = "UsersNew123!"
results = []
user_ids = []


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


def login(client, username, password=PASSWORD):
    return client.post("/api/auth/login", json={
        "username": username, "password": password,
    })


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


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

    created = {}
    for role in ("staff", "cajero", "mesero"):
        username = f"umgr_{role}_{SUFIX}"
        r = admin.post("/api/auth/register", json={
            "username": username, "password": PASSWORD, "role": role,
        })
        check(f"Admin crea usuario {role}", r.status_code == 201, brief(r))
        if r.status_code == 201:
            created[role] = {"id": r.json()["id"], "username": username}
            user_ids.append(r.json()["id"])

    r = admin.get("/api/users/")
    check("Admin lista usuarios", r.status_code == 200 and len(r.json()) > 0, brief(r))
    check(
        "La lista nunca expone password_hash",
        r.status_code == 200 and all(
            "password_hash" not in user and "password" not in user
            for user in r.json()
        ),
    )

    r = admin.get("/api/users/", params={"active_only": "true"})
    check(
        "Filtro active_only funciona",
        r.status_code == 200 and all(user["active"] for user in r.json()),
        brief(r),
    )

    r = admin.get("/api/users/", params={"skip": 0, "limit": 2})
    check("Paginación de usuarios", r.status_code == 200 and len(r.json()) <= 2, brief(r))

    if created:
        user_id = created["staff"]["id"]
        r = admin.get(f"/api/users/{user_id}")
        check("Admin obtiene usuario por ID", r.status_code == 200, brief(r))
        check(
            "Detalle no expone password_hash",
            r.status_code == 200 and "password_hash" not in r.json(),
        )

        r = admin.get("/api/users/no-es-un-id")
        check("ID de usuario inválido devuelve 400", r.status_code == 400, brief(r))
        r = admin.get("/api/users/000000000000000000000000")
        check("Usuario inexistente devuelve 404", r.status_code == 404, brief(r))

        r = admin.get("/api/auth/me")
        admin_id = r.json()["id"] if r.status_code == 200 else None
        r = admin.patch(f"/api/users/{admin_id}/active", json={"active": False})
        check(
            "Admin no puede desactivarse a sí mismo",
            r.status_code == 403,
            brief(r),
        )

        with httpx.Client(base_url=BASE, timeout=20) as client:
            r = login(client, created["staff"]["username"])
        staff_headers = bearer(r)
        with httpx.Client(base_url=BASE, timeout=20, headers=staff_headers) as staff:
            r = staff.get("/api/users/")
            check("No admin no puede listar usuarios", r.status_code == 403, brief(r))
            r = staff.get(f"/api/users/{user_id}")
            check("No admin no puede ver detalle", r.status_code == 403, brief(r))
            r = staff.patch(f"/api/users/{user_id}/active", json={"active": False})
            check("No admin no puede desactivar", r.status_code == 403, brief(r))
            r = staff.patch(
                f"/api/users/{user_id}/password",
                json={"new_password": NEW_PASSWORD},
            )
            check("No admin no puede cambiar contraseña", r.status_code == 403, brief(r))
            r = staff.patch(f"/api/users/{user_id}/role", json={"role": "admin"})
            check("No admin no puede cambiar rol", r.status_code == 403, brief(r))

        r = admin.patch(
            f"/api/users/{user_id}/password",
            json={"new_password": NEW_PASSWORD},
        )
        check("Admin cambia contraseña", r.status_code == 200, brief(r))
        check(
            "Se cierran sesiones anteriores",
            r.status_code == 200 and r.json()["sessions_closed"] >= 1,
            brief(r),
        )

        with httpx.Client(base_url=BASE, timeout=20, headers=staff_headers) as old:
            r = old.get("/api/auth/me")
            check("Token anterior deja de servir", r.status_code == 401, brief(r))

        bare = httpx.Client(base_url=BASE, timeout=20)
        r = login(bare, created["staff"]["username"])
        check("Contraseña antigua ya no funciona", r.status_code == 401, brief(r))
        r = login(bare, created["staff"]["username"], NEW_PASSWORD)
        check("Contraseña nueva funciona", r.status_code == 200, brief(r))
        bare.close()

        role_id = created["mesero"]["id"]
        r = admin.patch(f"/api/users/{role_id}/role", json={"role": "cajero"})
        check("Admin cambia rol", r.status_code == 200 and r.json()["role"] == "cajero", brief(r))
        r = admin.patch(f"/api/users/{role_id}/role", json={"role": "cocinero"})
        check("Rol inválido devuelve 422", r.status_code == 422, brief(r))
        with httpx.Client(base_url=BASE, timeout=20) as client:
            r = login(client, created["mesero"]["username"])
            role_headers = bearer(r) if r.status_code == 200 else {}
        with httpx.Client(base_url=BASE, timeout=20, headers=role_headers) as client:
            r = client.get("/api/auth/me")
            check(
                "Nuevo rol queda activo en el token",
                r.status_code == 200 and r.json()["role"] == "cajero",
                brief(r),
            )

        toggle_id = created["cajero"]["id"]
        r = admin.patch(f"/api/users/{toggle_id}/active", json={"active": False})
        check("Admin desactiva usuario", r.status_code == 200 and r.json()["active"] is False, brief(r))
        r = admin.get("/api/users/", params={"active_only": "true"})
        check(
            "Usuario desactivado no aparece en active_only",
            r.status_code == 200 and all(user["id"] != toggle_id for user in r.json()),
        )
        with httpx.Client(base_url=BASE, timeout=20) as client:
            r = login(client, created["cajero"]["username"])
            check("Usuario desactivado no puede entrar", r.status_code == 401, brief(r))
        r = admin.patch(f"/api/users/{toggle_id}/active", json={"active": True})
        check("Admin reactiva usuario", r.status_code == 200 and r.json()["active"] is True, brief(r))
        with httpx.Client(base_url=BASE, timeout=20) as client:
            r = login(client, created["cajero"]["username"])
            check("Usuario reactivado puede entrar", r.status_code == 200, brief(r))

    for user_id in user_ids:
        admin.patch(f"/api/users/{user_id}/active", json={"active": False})
    check("Usuarios de prueba desactivados", len(user_ids) == 3)

total_pass = results.count("PASS")
total_fail = results.count("FAIL")
print(f"RESUMEN: {total_pass} PASS / {total_fail} FAIL")
sys.exit(1 if total_fail else 0)
