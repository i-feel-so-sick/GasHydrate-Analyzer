"""Data structures and parsing defaults owned by the web application."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_TIME_COLUMN = "Время"
DEFAULT_DATA_COLUMNS = (
    {"column": "Давление", "unit": "0.1 бар", "required": True},
    {"column": "ТемператураГаза", "unit": "°C", "required": True},
    {"column": "ТемператураЖидкости", "unit": "°C", "required": True},
    {"column": "ТемператураВКоробе", "unit": "°C", "required": True},
    {"column": "ТемператураВКомнате", "unit": "°C", "required": True},
)


@dataclass
class ExperimentalData:
    """Aligned time axis and named measurement series."""

    hours: list[float]
    series: dict[str, list[float]]
    units: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        lengths = {len(self.hours), *(len(values) for values in self.series.values())}
        if len(lengths) != 1:
            raise ValueError("Все массивы данных должны иметь одинаковую длину")

    @property
    def size(self) -> int:
        return len(self.hours)


@dataclass(frozen=True)
class LegacySetup:
    """Validated setup values needed by legacy plotting and solubility."""

    name: str
    pressure_unit: str
    pressure_coefficient: float
    vessel_volume: float
    water_volume: float
    time_column: str
    data_columns: tuple[dict[str, Any], ...]


def get_default_data_columns() -> list[dict[str, Any]]:
    """Return independent copies of the default column mapping."""
    return [dict(item) for item in DEFAULT_DATA_COLUMNS]


def normalize_time_column(value: str | None) -> str:
    """Return a non-empty time column name."""
    normalized = str(value).strip() if value is not None else ""
    return normalized or DEFAULT_TIME_COLUMN


def normalize_data_columns(
    columns: Sequence[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Normalize user-provided legacy column definitions."""
    if not isinstance(columns, Sequence) or isinstance(columns, (str, bytes)):
        return []

    normalized: list[dict[str, Any]] = []
    for item in columns:
        if not isinstance(item, dict):
            continue
        raw_column = item.get("column", "")
        if not isinstance(raw_column, str):
            continue
        column = raw_column.strip()
        if not column:
            continue
        raw_unit = item.get("unit", "")
        unit = raw_unit.strip() if isinstance(raw_unit, str) else ""
        normalized.append(
            {
                "column": column,
                "unit": unit,
                "required": _normalize_required_flag(item.get("required", True)),
            }
        )
    return normalized


def _normalize_required_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"true", "1", "yes", "да"}:
            return True
        if normalized in {"false", "0", "no", "нет"}:
            return False
    logger.warning(
        "Некорректный флаг required %r; колонка считается обязательной",
        value,
    )
    return True
