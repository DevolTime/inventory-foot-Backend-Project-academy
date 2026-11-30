"""Conversiones a las unidades base del sistema: g, ml y unit."""

from decimal import Decimal, ROUND_HALF_UP
from app.core.exceptions import IncompatibleUnitError, InvalidUnitError


_FACTOR_TO_BASE = {
    "kg": Decimal("1000"),
    "g": Decimal("1"),
    "l": Decimal("1000"),
    "ml": Decimal("1"),
    "unit": Decimal("1"),
}

_BASE_UNIT = {
    "kg": "g",
    "g": "g",
    "l": "ml",
    "ml": "ml",
    "unit": "unit",
}

_DIMENSION = {
    "g": "weight",
    "ml": "volume",
    "unit": "count",
}


def get_base_unit(unit: str) -> str:
    """Devuelve la unidad base (g, ml o unit) para una unidad válida."""
    try:
        return _BASE_UNIT[unit]
    except KeyError:
        raise InvalidUnitError(f"Unidad no válida: {unit}") from None

def get_dimension(unit: str) -> str:
    """Devuelve weight, volume o count según la unidad base."""
    return _DIMENSION[get_base_unit(unit)]

def ensure_same_dimension(unit: str, reference_unit: str) -> None:
    """Impide mezclar peso, volumen y unidades."""
    if get_dimension(unit) != get_dimension(reference_unit):
        raise IncompatibleUnitError(
            f"No se puede convertir '{unit}' a '{reference_unit}': "
            "son magnitudes distintas"
        )

def convert_to_base(quantity: float | int | str | Decimal, unit: str) -> int:
    """Convierte una cantidad a unidad base con redondeo HALF_UP."""
    get_base_unit(unit)  # valida la unidad
    factor = _FACTOR_TO_BASE[unit]
    value = Decimal(str(quantity)) * factor
    if value < 0:
        raise ValueError("La cantidad no puede ser negativa")
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))