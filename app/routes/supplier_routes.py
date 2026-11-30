from fastapi import APIRouter, Depends, HTTPException, Query

from app.schemas.supplier_schema import (
    SupplierCreate,
    SupplierResponse,
    SupplierUpdate,
)
from app.services.supplier_service import (
    create_supplier,
    deactivate_supplier,
    get_supplier_by_id,
    get_suppliers,
    update_supplier,
)
from app.services.auth_service import get_current_manager, get_current_user

router = APIRouter(
    prefix="/api/suppliers",
    tags=["Suppliers"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/", response_model=SupplierResponse, status_code=201)
async def create_new_supplier(
    data: SupplierCreate,
    _manager: dict = Depends(get_current_manager),
):
    return await create_supplier(data)


@router.get("/", response_model=list[SupplierResponse])
async def list_suppliers(active_only: bool = Query(default=True)):
    return await get_suppliers(active_only)


@router.get("/{supplier_id}", response_model=SupplierResponse)
async def get_supplier(supplier_id: str):
    supplier = await get_supplier_by_id(supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return supplier


@router.put("/{supplier_id}", response_model=SupplierResponse)
async def update_existing_supplier(
    supplier_id: str,
    data: SupplierUpdate,
    _manager: dict = Depends(get_current_manager),
):
    supplier = await update_supplier(supplier_id, data)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return supplier


@router.delete("/{supplier_id}")
async def delete_supplier(
    supplier_id: str,
    _manager: dict = Depends(get_current_manager),
):
    supplier = await deactivate_supplier(supplier_id)
    if supplier is None:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    return {
        "message": "Proveedor desactivado correctamente",
        "supplier": supplier,
    }
