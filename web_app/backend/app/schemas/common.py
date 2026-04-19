"""Общие DTO, используемые в нескольких эндпоинтах."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class DataColumnSchema(BaseModel):
    """Описание одной колонки данных в пользовательском маппинге.

    Attributes:
        column: Имя колонки в исходном файле.
        unit: Единица измерения (для подписи осей графика).
        required: Флаг обязательности (отсутствие колонки → ошибка парсинга).
    """

    column: str
    unit: str = ""
    required: bool = True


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

    id: str
    title: str
    description: str = ""
    traces: list[dict[str, Any]]
    layout: dict[str, Any]
    role: str | None = None
