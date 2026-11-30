from datetime import datetime, timezone

from pydantic import BaseModel, Field


class RecipeIngredient(BaseModel):
    """Ingrediente de una receta, ya convertido a unidad base."""

    ingredient_id: str
    ingredient_name: str
    quantity: float = Field(gt=0)
    unit: str
    quantity_base: int = Field(gt=0)
    unit_base: str


class Recipe(BaseModel):
    name: str
    price: float = Field(gt=0)
    ingredients: list[RecipeIngredient]
    active: bool = True
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
