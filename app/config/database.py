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

async def connect_to_mongo():
    """Comprobar la conexion con MongoDB """
    await client.admin.command("ping")
    print("MongoDB conectado correctamente")

async def close_mongo_connection():
    """Cerrar la conexion con MonogoDB"""
    await client.close()
    print("Conexion con MongoDB cerrada")