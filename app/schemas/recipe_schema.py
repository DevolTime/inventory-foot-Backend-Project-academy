from datetime import datetime

from pydantic import BaseModel, Field

from app.models.recipe import RecipeIngredient
from app.schemas.ingredient_schema import Unit


class RecipeIngredientCreate(BaseModel):
    ingredient_id: str
    quantity: float = Field(gt=0, description="Cantidad por plato")
    unit: Unit


class RecipeCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    price: float = Field(gt=0, description="Precio por plato")
    ingredients: list[RecipeIngredientCreate] = Field(min_length=1)


class RecipeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    price: float | None = Field(default=None, gt=0)
    ingredients: list[RecipeIngredientCreate] | None = Field(
        default=None, min_length=1
    )


class RecipeActiveUpdate(BaseModel):
    active: bool


class RecipeResponse(BaseModel):
    id: str
    name: str
    price: float
    ingredients: list[RecipeIngredient]
    active: bool
    created_at: datetime
    updated_at: datetime
