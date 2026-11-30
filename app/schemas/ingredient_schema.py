from enum import Enum

from pydantic import BaseModel, Field

# Re-exportamos las conversiones: el resto del código puede seguir
# importándolas desde aquí, pero la lógica vive en app/core/units.py
from app.core.units import convert_to_base, get_base_unit


class Unit(str, Enum):
    KG = "kg"
    G = "g"
    L = "l"
    ML = "ml"
    UNIT = "unit"


class IngredientCreate(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=100,
        description="Nombre del ingrediente",
    )
    category: str = Field(
        min_length=2,
        max_length=50,
    )
    quantity: float = Field(
        ge=0,
        description="Cantidad inicial en la unidad indicada",
    )
    unit: Unit
    minimum_stock: int = Field(
        default=0,
        ge=0,
        description="Stock mínimo para alertas",
    )


class IngredientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    category: str | None = Field(default=None, min_length=2, max_length=50)
    quantity: float | None = Field(default=None, ge=0)
    unit: Unit | None = None
    minimum_stock: int | None = Field(default=None, ge=0)
    active: bool | None = Field(
        default=None,
        description="Permite reactivar un ingrediente desactivado",
    )