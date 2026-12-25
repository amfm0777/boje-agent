"""Cálculo de plazos en días hábiles, naturales, meses y años.

Solo se descuentan los festivos nacionales de ``data/festivos.yaml``. Si falta la lista de un
año, el plazo no se calcula: es mejor dejarlo pendiente que dar una fecha equivocada.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import TypeAdapter

Unidad = Literal["dias_habiles", "dias_naturales", "meses", "anios"]
Festivos = dict[int, set[date]]


def load_festivos(path: Path) -> Festivos:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    festivos: Festivos = TypeAdapter(Festivos).validate_python(raw)
    for year, days in festivos.items():
        if any(d.year != year for d in days):
            raise ValueError(f"{path}: hay festivos fuera del año {year}")
    return festivos


def es_habil(day: date, festivos: Festivos) -> bool | None:
    if day.year not in festivos:
        return None
    return day.weekday() < 5 and day not in festivos[day.year]


def siguiente_habil(day: date, festivos: Festivos) -> date | None:
    """El propio día si es hábil; si no, el primero hábil (art. 30.5 de la Ley 39/2015)."""
    while (habil := es_habil(day, festivos)) is False:
        day += timedelta(days=1)
    return day if habil else None


def _suma_meses(inicio: date, meses: int) -> date:
    total = inicio.month - 1 + meses
    year, month = inicio.year + total // 12, total % 12 + 1
    return date(year, month, min(inicio.day, calendar.monthrange(year, month)[1]))


def fin_de_plazo(inicio: date, cantidad: int, unidad: Unidad, festivos: Festivos) -> date | None:
    """Último día del plazo que empieza a contar el día siguiente a ``inicio``."""
    if unidad == "dias_naturales":
        return inicio + timedelta(days=cantidad)
    if unidad == "meses":
        return _suma_meses(inicio, cantidad)
    if unidad == "anios":
        return _suma_meses(inicio, cantidad * 12)
    day = inicio
    while cantidad > 0:
        day += timedelta(days=1)
        habil = es_habil(day, festivos)
        if habil is None:
            return None
        cantidad -= habil
    return day
