"""Construye filtros de fecha UTC reutilizables para consultas Mongo."""

from datetime import date, datetime, time, timedelta, timezone

from app.core.exceptions import InvalidDateRangeError


def date_range_query(
    start_date: date | None,
    end_date: date | None,
    field: str = "sold_at",
) -> dict:
    """
    Devuelve un filtro Mongo inclusivo para ambas fechas.

    Las fechas se interpretan como días UTC porque la API guarda `sold_at`
    y `created_at` en UTC. `end_date` se convierte en '< del día siguiente'
    para incluir el día completo sin depender de la hora de corte local.
    """
    if start_date and end_date and end_date < start_date:
        raise InvalidDateRangeError(
            "La fecha de inicio no puede ser posterior a la fecha de fin"
        )

    conditions: dict = {}
    if start_date:
        conditions["$gte"] = datetime.combine(
            start_date, time.min, tzinfo=timezone.utc
        )
    if end_date:
        conditions["$lt"] = datetime.combine(
            end_date + timedelta(days=1), time.min, tzinfo=timezone.utc
        )

    return {field: conditions} if conditions else {}
