"""Helper de pruebas: asegura un admin de prueba y devuelve headers Bearer.

Es totalmente síncrono para poder llamarlo desde suites async y sync.
"""

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app.core.security import hash_password
from app.models.user import User

load_dotenv(Path(PROJECT) / ".env")

BASE = "http://127.0.0.1:8000"
USERNAME = "auth_test_admin_2026"
PASSWORD = "TestPass123!"

_sync = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000)
_db = _sync[os.getenv("DATABASE_NAME")]


def _ensure_admin() -> None:
    existing = _db["users"].find_one({"username": USERNAME})
    if existing is None:
        document = User(
            username=USERNAME,
            password_hash=hash_password(PASSWORD),
            role="admin",
        ).model_dump()
        try:
            _db["users"].insert_one(document)
        except DuplicateKeyError:
            pass
    else:
        _db["users"].update_one(
            {"_id": existing["_id"]}, {"$set": {"active": True}}
        )


def auth_headers() -> dict[str, str]:
    """Crea (si hace falta) el admin de prueba y devuelve el header Bearer."""
    _ensure_admin()
    with httpx.Client(base_url=BASE, timeout=15) as client:
        response = client.post(
            "/api/auth/login",
            json={"username": USERNAME, "password": PASSWORD},
        )
        response.raise_for_status()
        return {"Authorization": f"Bearer {response.json()['access_token']}"}
