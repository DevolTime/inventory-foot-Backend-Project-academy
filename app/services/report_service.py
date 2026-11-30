from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from bson import ObjectId

from app.config.database import database
from app.core.date_range import date_range_query


def _naive(value: datetime) -> datetime:
    """Compara fechas con o sin zona horaria sin mezclar tipos."""
    return value.replace(tzinfo=None) if value.tzinfo else value


async def get_sales_summary(
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    query = date_range_query(start_date, end_date)
    sales = [doc async for doc in database["sales"].find(query)]

    by_day: dict[date, dict] = defaultdict(
        lambda: {"sales_count": 0, "dishes_sold": 0, "revenue": 0.0}
    )
    total_dishes = 0
    total_revenue = 0.0

    for sale in sales:
        moment = sale.get("sold_at") or sale.get("created_at")
        if not isinstance(moment, datetime):
            continue
        day = moment.date()
        dishes = int(sale.get("quantity", 0))
        revenue = float(sale.get("total_price", 0))

        by_day[day]["sales_count"] += 1
        by_day[day]["dishes_sold"] += dishes
        by_day[day]["revenue"] += revenue
        total_dishes += dishes
        total_revenue += revenue

    daily = [
        {
            "date": day,
            "sales_count": values["sales_count"],
            "dishes_sold": values["dishes_sold"],
            "revenue": round(values["revenue"], 2),
        }
        for day, values in sorted(by_day.items())
    ]
    count = len(sales)
    return {
        "start_date": start_date,
        "end_date": end_date,
        "sales_count": count,
        "dishes_sold": total_dishes,
        "revenue": round(total_revenue, 2),
        "average_ticket": round(total_revenue / count, 2) if count else 0.0,
        "by_day": daily,
    }


async def get_top_recipes(
    limit: int = 5,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict]:
    query = date_range_query(start_date, end_date)
    pipeline = [
        {"$match": query},
        {
            "$group": {
                "_id": {
                    "recipe_id": "$recipe_id",
                    "recipe_name": "$recipe_name",
                },
                "dishes_sold": {"$sum": "$quantity"},
                "revenue": {"$sum": "$total_price"},
            }
        },
        {
            "$sort": {
                "dishes_sold": -1,
                "revenue": -1,
                "_id.recipe_name": 1,
            }
        },
        {"$limit": limit},
    ]
    result = []
    cursor = await database["sales"].aggregate(pipeline)
    async for doc in cursor:
        result.append(
            {
                "recipe_id": doc["_id"]["recipe_id"],
                "recipe_name": doc["_id"]["recipe_name"],
                "dishes_sold": int(doc["dishes_sold"]),
                "revenue": round(float(doc["revenue"]), 2),
            }
        )
    return result


async def get_expiring_batches(days: int = 7) -> list[dict]:
    """
    Lotes con stock y vencimiento dentro de `days` días, incluidos los
    vencidos. `days=0` muestra solo vencidos y los que vencen hoy.
    """
    batches = [
        doc
        async for doc in database["batches"].find(
            {
                "quantity": {"$gt": 0},
                "expiration_date": {"$ne": None},
            }
        )
    ]

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    limit = now + timedelta(days=days)
    batches = [
        batch
        for batch in batches
        if _naive(batch["expiration_date"]) <= limit
    ]
    batches.sort(key=lambda batch: _naive(batch["expiration_date"]))

    ingredient_ids = {
        batch["ingredient_id"]
        for batch in batches
        if ObjectId.is_valid(batch.get("ingredient_id", ""))
    }
    names = {
        str(doc["_id"]): doc["name"]
        async for doc in database["ingredients"].find(
            {"_id": {"$in": [ObjectId(value) for value in ingredient_ids]}}
        )
    }

    result = []
    for batch in batches:
        expiration = batch["expiration_date"]
        result.append(
            {
                "batch_id": str(batch["_id"]),
                "ingredient_id": batch["ingredient_id"],
                "ingredient_name": names.get(
                    batch["ingredient_id"], "Ingrediente no disponible"
                ),
                "code": batch.get("code", ""),
                "expiration_date": expiration,
                "remaining_quantity": int(batch["quantity"]),
                "unit_base": batch["unit_base"],
                "days_until_expiration": (
                    _naive(expiration).date() - now.date()
                ).days,
            }
        )
    return result
