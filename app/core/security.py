"""Seguridad básica sin dependencias externas."""

import base64
import hashlib
import hmac
import os
import secrets

ITERATIONS = 200_000


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def hash_password(password: str) -> str:
    """Devuelve pbkdf2_sha256$iteraciones$salt$hash."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, ITERATIONS
    )
    return (
        f"pbkdf2_sha256${ITERATIONS}${_b64encode(salt)}${_b64encode(digest)}"
    )


def verify_password(password: str, stored: str) -> bool:
    """Comprueba una contraseña contra el hash guardado."""
    try:
        algorithm, iterations, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            _b64decode(salt),
            int(iterations),
        )
        return hmac.compare_digest(digest, _b64decode(expected))
    except (ValueError, TypeError):
        return False


def generate_token() -> str:
    """Token opaco de 256 bits."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Solo guardamos el hash del token en MongoDB."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
