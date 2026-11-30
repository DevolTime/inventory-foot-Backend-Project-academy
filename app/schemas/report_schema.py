from datetime import date, datetime

from pydantic import BaseModel


class DailySales(BaseModel):
    date: date
    sales_count: int
    dishes_sold: int
    revenue: float


class SalesSummary(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    sales_count: int
    dishes_sold: int
    revenue: float
    average_ticket: float
    by_day: list[DailySales]


class TopRecipe(BaseModel):
    recipe_id: str
    recipe_name: str
    dishes_sold: int
    revenue: float


class ExpiringBatch(BaseModel):
    batch_id: str
    ingredient_id: str
    ingredient_name: str
    code: str
    expiration_date: datetime
    remaining_quantity: int
    unit_base: str
    days_until_expiration: int
