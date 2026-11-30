import os
from pathlib import Path

from dotenv import load_dotenv
from pymongo import AsyncMongoClient

# Conector env
BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

# Variable de entorno
MONGO_URI = os.getenv("MONGO_URI")
DATABASE_NAME = os.getenv("DATABASE_NAME")

if not MONGO_URI or not DATABASE_NAME:
    raise ValueError("Falta configurar Mongo Uri o Data Base")

# Cliente Mongo
client = AsyncMongoClient(
    MONGO_URI,
    serverSelectionTimeoutMS=5000
)

# Selecciona la base de datos
database = client[DATABASE_NAME]

async def ensure_indexes() -> None:
    """Crea los índices usados por las consultas habituales."""
    await database["ingredients"].create_index(
        [("active", 1), ("quantity", 1)], name="active_quantity"
    )
    await database["inventory_movements"].create_index(
        [("ingredient_id", 1), ("created_at", -1)], name="ingredient_created"
    )
    await database["inventory_movements"].create_index(
        [("movement_type", 1), ("created_at", -1)], name="type_created"
    )
    await database["inventory_movements"].create_index(
        [("user_id", 1), ("created_at", -1)], name="user_created"
    )
    await database["purchases"].create_index(
        [("user_id", 1), ("purchased_at", -1)], name="user_purchased"
    )
    await database["batches"].create_index(
        [("ingredient_id", 1), ("quantity", 1)], name="ingredient_quantity"
    )
    await database["purchases"].create_index(
        [("supplier_id", 1), ("purchased_at", -1)], name="supplier_purchased"
    )
    await database["suppliers"].create_index(
        [("active", 1), ("name", 1)], name="active_name"
    )
    await database["recipes"].create_index(
        [("active", 1), ("name", 1)], name="active_name"
    )
    await database["sales"].create_index(
        [("user_id", 1), ("sold_at", -1)], name="user_sold"
    )
    await database["sales"].create_index(
        [("recipe_id", 1), ("sold_at", -1)], name="recipe_sold"
    )
    await database["sales"].create_index(
        [("sold_at", -1)], name="sold_at"
    )
    await database["batches"].create_index(
        [("expiration_date", 1), ("quantity", 1)], name="expiration_quantity"
    )
    await database["users"].create_index(
        [("username", 1)], name="username_unique", unique=True
    )
    await database["sessions"].create_index(
        [("token_hash", 1)], name="token_hash_unique", unique=True
    )
    await database["sessions"].create_index(
        [("expires_at", 1)], name="sessions_expiry", expireAfterSeconds=0
    )


async def connect_to_mongo():
    """Comprobar la conexion con MongoDB """
    await client.admin.command("ping")
    await ensure_indexes()
    print("MongoDB conectado correctamente")

async def close_mongo_connection():
    """Cerrar la conexion con MonogoDB"""
    await client.close()
    print("Conexion con MongoDB cerrada")