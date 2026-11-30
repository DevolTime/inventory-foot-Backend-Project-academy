"""Crea el primer usuario administrador de forma interactiva."""

import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.database import client
from app.core.exceptions import DomainError
from app.schemas.user_schema import Role, UserCreate
from app.services.auth_service import register_user


async def main() -> None:
    username = input("Usuario: ").strip()
    email = input("Email (opcional): ").strip() or None
    password = getpass.getpass("Contraseña (mínimo 8 caracteres): ")
    confirm = getpass.getpass("Repite la contraseña: ")

    if password != confirm:
        print("Las contraseñas no coinciden. No se creó nada.")
        return

    try:
        user = await register_user(
            UserCreate(
                username=username,
                email=email,
                password=password,
                role=Role.ADMIN,
            )
        )
        print(f"Administrador creado: {user['username']}")
    except DomainError as exc:
        print(f"No se pudo crear el administrador: {exc.detail}")
    finally:
        await client.close()


asyncio.run(main())
