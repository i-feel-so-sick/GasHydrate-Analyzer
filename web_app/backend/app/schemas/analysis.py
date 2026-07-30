"""DTO эндпоинтов загрузки и анализа файла."""

from __future__ import annotations

from typing import Any
from typing import Optional

from pydantic import BaseModel
from pydantic import Field

from app.schemas.common import ChartSpec
from app.schemas.common import DataColumnSchema
from app.schemas.common import NonEmptyString
from app.schemas.setup import PlotSettingsPayload
from app.schemas.setup import SetupPayload


class FileInspectionResponse(BaseModel):
    """Ответ эндпоинта ``POST /api/files/inspect``.

    Attributes:
        filename: Имя загруженного файла.
        columns: Список колонок, обнаруженных в файле.
        preview_rows: Первые несколько строк для предпросмотра.
        suggested_time_column: Автоопределённая колонка времени.
        suggested_data_columns: Автоопределённые колонки данных с единицами.
    """

    filename: NonEmptyString
    columns: list[str]
    preview_rows: list[dict[str, Any]]
    suggested_time_column: Optional[str] = None
    suggested_data_columns: list[DataColumnSchema] = Field(default_factory=list)


class AnalysisResponse(BaseModel):
    """Ответ эндпоинта ``POST /api/analyze``."""

    filename: NonEmptyString
    metadata: dict[str, str]
    columns: list[str]
    units: dict[str, str]
    row_count: int
    time_range: dict[str, float]
    setup: SetupPayload
    plot_settings: PlotSettingsPayload
    data_charts: list[ChartSpec]
    solubility_charts: list[ChartSpec]
    preview_rows: list[dict[str, Any]]
    warnings: list[str] = Field(default_factory=list)
    file_token: Optional[str] = None
    timestamps_iso: list[str] = Field(default_factory=list)


class InstallationAnalysisRequest(BaseModel):
    """Параметры запроса ``POST /api/installations/analyze``.

    Передаются вместе с файлом в ``multipart/form-data`` как JSON-строка.

    Attributes:
        installation: Ключ установки (см. ``InstallationKey``).
        time_column: Имя колонки времени; если ``None`` — используется дефолт
            парсера.
        column_overrides: Переопределения маппинга «роль → имя колонки» из UI.
            Ключи — строковые значения ``ChannelRole``.
        unit_overrides: Исходные единицы каналов «роль → единица». Давление
            нормализуется в ``0.1 бар``, температура — в ``°C``.
    """

    installation: NonEmptyString
    time_column: Optional[NonEmptyString] = None
    column_overrides: dict[str, NonEmptyString] = Field(default_factory=dict)
    unit_overrides: dict[str, NonEmptyString] = Field(default_factory=dict)


class InstallationAnalysisResponse(BaseModel):
    """Ответ ``POST /api/installations/analyze``.

    В отличие от legacy-``AnalysisResponse`` (CO₂-solubility), несёт
    ``file_token`` — клиент использует его для последующего вызова
    ``POST /api/transition`` без перезагрузки файла.

    Attributes:
        filename: Имя файла от клиента.
        installation_key: Ключ установки, под которую шёл анализ.
        installation_label: Человекочитаемое название установки.
        file_token: Токен для повторного обращения к файлу из
            ``/api/transition``.
        timestamps_iso: ISO-timestamp-ы строк файла (ось X графиков, также
            используется клиентом для точной привязки маркеров).
        hours: Те же точки по оси X в часах от начала.
        row_count: Число строк в очищенном датасете.
        charts: Список Plotly-графиков, построенных для этой установки.
        metadata: Текстовые метаданные (имя файла, число строк, интервал
            времени и т.п.).
        warnings: Предупреждения, сформированные сервисом.
    """

    filename: NonEmptyString
    installation_key: NonEmptyString
    installation_label: NonEmptyString
    file_token: NonEmptyString
    timestamps_iso: list[str]
    hours: list[float]
    row_count: int
    charts: list[ChartSpec]
    metadata: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
