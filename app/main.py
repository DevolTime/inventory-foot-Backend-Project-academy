import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import OperationFailure
from app.config.database import connect_to_mongo, close_mongo_connection
from app.core.database_errors import (
    REPLICA_SET_DETAIL,
    is_replica_set_transaction_error,
)
from app.core.exceptions import DomainError
from app.routes.ingredient_routes import router as ingredient_router
from app.routes.inventory_movement_routes import router as movement_router
from app.routes.inventory_routes import router as inventory_router
from app.routes.batch_routes import router as batch_router
from app.routes.supplier_routes import router as supplier_router
from app.routes.purchase_routes import router as purchase_router
from app.routes.waste_routes import router as waste_router
from app.routes.recipe_routes import router as recipe_router
from app.routes.sale_routes import router as sale_router
from app.routes.report_routes import router as report_router
from app.routes.auth_routes import router as auth_router
from app.routes.user_routes import router as user_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect_to_mongo()
    yield
    await close_mongo_connection()


app = FastAPI(
    title="Restaurant Management API",
    description="API para gestionar el restaurante",
    version="1.0.0",
    lifespan=lifespan,
)

# Orígenes permitidos para el frontend. Se pueden ampliar con la variable
# ALLOWED_ORIGINS (separada por comas) sin tocar código.
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:4200,http://127.0.0.1:4200",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DomainError)
async def domain_error_handler(request, exc: DomainError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


@app.exception_handler(OperationFailure)
async def mongo_operation_error_handler(request, exc: OperationFailure):
    """Devuelve una pista clara si MongoDB no soporta transacciones."""
    if is_replica_set_transaction_error(exc):
        return JSONResponse(
            status_code=503,
            content={"detail": REPLICA_SET_DETAIL},
        )
    return JSONResponse(
        status_code=500,
        content={"detail": "Error de base de datos."},
    )


app.include_router(ingredient_router)
app.include_router(movement_router)
app.include_router(inventory_router)
app.include_router(batch_router)
app.include_router(supplier_router)
app.include_router(purchase_router)
app.include_router(waste_router)
app.include_router(recipe_router)
app.include_router(sale_router)
app.include_router(report_router)
app.include_router(auth_router)
app.include_router(user_router)


@app.get("/")
async def home():
    return {
        "message": "Backend del restaurante funcionando correctamente",
    }

@app.get("/api/health")
async def health_check():
    return {
        "status": "online",
        "message": "Restaurant API is running",
    }
