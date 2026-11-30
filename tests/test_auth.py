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

from auth_helper import PASSWORD, USERNAME, auth_headers

load_dotenv(Path(PROJECT) / ".env")
sync_db = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000)[
    os.getenv("DATABASE_NAME")
]

BASE = "http://127.0.0.1:8000"
SUFIX = uuid.uuid4().hex[:6]
STAFF = f"auth_staff_{SUFIX}"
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


def deactivate_test_users():
    sync_db["users"].update_many(
        {"username": {"$regex": r"^auth_staff_"}},
        {"$set": {"active": False}},
    )


with httpx.Client(base_url=BASE, timeout=15) as client:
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

    # Bootstrap del admin de prueba (contraseña nunca se muestra).
    auth_headers()

    # /health público, inventario privado.
    check("/api/health público", client.get("/api/health").status_code == 200)
    r = client.get("/api/ingredients/")
    check("Sin token -> 401", r.status_code == 401, f"{r.status_code} {body(r)}")
    r = client.get(
        "/api/ingredients/",
        headers={"Authorization": "Bearer token-inventado"},
    )
    check("Token inválido -> 401", r.status_code == 401, f"{r.status_code} {body(r)}")

    # Login incorrecto / correcto.
    r = client.post(
        "/api/auth/login",
        json={"username": USERNAME, "password": "contraseña-mala"},
    )
    check("Login con contraseña incorrecta -> 401", r.status_code == 401, f"{r.status_code} {body(r)}")
    r = client.post(
        "/api/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
    )
    ok = r.status_code == 200 and r.json()["token_type"] == "bearer" and r.json()["expires_in"] == 86400
    check("Login correcto devuelve token", ok, f"{r.status_code} {list(body(r))}")
    admin_token = r.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    r = client.get("/api/auth/me", headers=admin_headers)
    ok = r.status_code == 200 and r.json()["username"] == USERNAME and r.json()["role"] == "admin"
    check("/me devuelve el admin", ok, json.dumps(body(r), ensure_ascii=False)[:200])
    check("/me no expone password_hash", "password_hash" not in r.text)
    check("Ruta protegida con token -> 200", client.get("/api/ingredients/", headers=admin_headers).status_code == 200)

    # Registro solo para admin.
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
    ok = r.status_code == 201 and r.json()["role"] == "staff"
    check("Admin crea usuario staff", ok, json.dumps(body(r), ensure_ascii=False)[:200])
    check("Registro no devuelve password_hash", "password_hash" not in r.text)

    r = client.post(
        "/api/auth/login",
        json={"username": STAFF, "password": "StaffPass123!"},
    )
    check("Staff puede hacer login", r.status_code == 200, f"{r.status_code} {list(body(r))}")
    staff_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = client.post(
        "/api/auth/register",
        headers=staff_headers,
        json={"username": f"otro_{SUFIX}", "password": "OtroPass123!"},
    )
    check("Staff no puede registrar -> 403", r.status_code == 403, f"{r.status_code} {body(r)}")

    r = client.post(
        "/api/auth/register",
        headers=admin_headers,
        json={"username": STAFF, "password": "StaffPass123!"},
    )
    check("Usuario duplicado -> 409", r.status_code == 409, f"{r.status_code} {body(r)}")

    r = client.post(
        "/api/auth/register",
        headers=admin_headers,
        json={"username": "nombre con espacios", "password": "StaffPass123!"},
    )
    check("Usuario con formato inválido -> 422", r.status_code == 422, f"{r.status_code}")

    r = client.post("/api/auth/logout", headers=staff_headers)
    check("Logout del staff -> 200", r.status_code == 200, f"{r.status_code} {body(r)}")
    r = client.get("/api/auth/me", headers=staff_headers)
    check("Token cerrado ya no sirve -> 401", r.status_code == 401, f"{r.status_code}")
    check("Token del admin sigue válido", client.get("/api/auth/me", headers=admin_headers).status_code == 200)

    spec = client.get("/openapi.json").json()
    paths = set(spec["paths"])
    expected = {"/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/auth/register"}
    check("Swagger documenta las 4 rutas de auth", expected.issubset(paths), sorted(expected - paths))
    check("Swagger registra esquema Bearer", "HTTPBearer" in spec.get("components", {}).get("securitySchemes", {}))

deactivate_test_users()

passed = sum(1 for s in results if s == "PASS")
failed = len(results) - passed
print(f"\nRESUMEN: {passed} PASS / {failed} FAIL")
sys.exit(1 if failed else 0)
