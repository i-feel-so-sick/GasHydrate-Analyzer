"""Общие DTO, используемые в нескольких эндпоинтах."""

from __future__ import annotations

import math
from numbers import Real
from typing import Annotated
from typing import Any

from pydantic import BaseModel
from pydantic import StringConstraints
from pydantic import ValidationInfo
from pydantic import field_validator

from visualize_app.utils.pressure_units import normalize_pressure_unit

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def reject_boolean_number(value: Any) -> Any:
    """Prevent JSON booleans from being coerced to ``0``/``1`` numbers."""
    if isinstance(value, bool):
        raise ValueError("Булево значение нельзя использовать вместо числа")
    return value


def looks_like_pressure_column(column: str) -> bool:
    """Return whether a legacy column name denotes a pressure channel."""
    normalized = column.strip().casefold()
    return "давлен" in normalized or "pressure" in normalized


def ensure_finite_json_numbers(value: Any, *, path: str = "value") -> Any:
    """Reject NaN/Infinity hidden inside otherwise untyped JSON structures."""
    if isinstance(value, Real) and not isinstance(value, bool):
        if not math.isfinite(value):
            raise ValueError(f"{path} содержит NaN или бесконечность")
        return value
    if isinstance(value, dict):
        for key, item in value.items():
            ensure_finite_json_numbers(item, path=f"{path}.{key}")
        return value
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            ensure_finite_json_numbers(item, path=f"{path}[{index}]")
    return value


class DataColumnSchema(BaseModel):
    """Описание одной колонки данных в пользовательском маппинге.

    Attributes:
        column: Имя колонки в исходном файле.
        unit: Единица измерения (для подписи осей графика).
        required: Флаг обязательности (отсутствие колонки → ошибка парсинга).
    """

    column: NonEmptyString
    unit: str = ""
    required: bool = True

    @field_validator("unit")
    @classmethod
    def validate_unit(cls, value: str, info: ValidationInfo) -> str:
        """Normalize explicit pressure units while preserving empty inheritance.

        An empty pressure unit deliberately means "inherit ``setup.pressure_unit``".
        A non-empty unknown unit must not silently fall back to that default,
        otherwise the same numbers can be plotted with an incorrect scale.
        """
        normalized_value = value.strip()
        column = str(info.data.get("column", ""))
        if not normalized_value or not looks_like_pressure_column(column):
            return normalized_value

        pressure_unit = normalize_pressure_unit(normalized_value)
        if not pressure_unit:
            raise ValueError(
                f"Неизвестная единица давления '{normalized_value}' для колонки '{column}'"
            )
        return pressure_unit


class ChartSpec(BaseModel):
    """JSON-совместимое описание графика Plotly.

    Attributes:
        id: Уникальный идентификатор графика (для переиспользования на клиенте).
        title: Заголовок графика.
        description: Пояснительный текст (показывается под заголовком).
        traces: Массив trace-объектов Plotly.
        layout: Объект layout Plotly.
        role: Логическая роль графика (``"pressure"``, ``"gas_temperature"`` и
            т.п.). Нужна клиенту, чтобы сопоставлять клик и маркеры на нужный
            график.
    """

    id: NonEmptyString
    title: NonEmptyString
    description: str = ""
    traces: list[dict[str, Any]]
    layout: dict[str, Any]
    role: str | None = None

    @field_validator("traces", "layout")
    @classmethod
    def reject_non_finite_numbers(cls, value: Any) -> Any:
        return ensure_finite_json_numbers(value)
