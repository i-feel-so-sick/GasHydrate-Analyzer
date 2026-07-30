"""
Фасад анализа файла эксперимента под конкретную установку.

Сервис объединяет три вещи:

* выбор ``Installation`` по ключу из запроса;
* вызов ``DataParser`` под профиль каналов установки;
* построение графиков через ``ChartBuilder`` из реестра.

Модуль — композиционный слой между доменом и API: ничего не знает о FastAPI,
только о доменных типах и сервисных интерфейсах. Это позволяет переиспользовать
его в юнит-тестах и при миграции на gRPC/CLI.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole
from app.domain.errors import ValidationError
from app.domain.installation import Installation
from app.domain.installation import resolve_installation
from app.schemas.common import ChartSpec
from app.services.parsing.excel_parser import ExcelDataParser
from app.services.parsing.parser import DataParser
from app.services.parsing.parser import ParsedDataset
from app.services.plotting.builder import MAX_CHART_POINTS
from app.services.plotting.builder import resolve_chart_builder


@dataclass(frozen=True)
class InstallationAnalysis:
    """Результат анализа файла под установку.

    Attributes:
        installation: Экземпляр установки, под которую шёл анализ.
        dataset: Распарсенный датасет с сериями по ролям каналов.
        charts: Готовые Plotly-спеки для отображения.
    """

    installation: Installation
    dataset: ParsedDataset
    charts: list[ChartSpec]
    warnings: tuple[str, ...] = ()


class InstallationAnalysisService:
    """Оркестратор: установка → парсер → графики.

    Attributes:
        parser: Парсер данных; по умолчанию ``ExcelDataParser``. Интерфейс
            ``DataParser`` позволяет позже подменить CSV/JSON/бинарными
            адаптерами без изменений в API-слое.
    """

    def __init__(self, *, parser: DataParser | None = None) -> None:
        self._parser: DataParser = parser or ExcelDataParser()

    def analyze(
        self,
        *,
        installation_key: str,
        file_path: Path,
        column_overrides: dict[ChannelRole, str] | None = None,
        time_column: str | None = None,
        unit_overrides: dict[ChannelRole, str] | None = None,
    ) -> InstallationAnalysis:
        """Выполнить анализ файла под заданную установку.

        Args:
            installation_key: Строковый ключ установки (см. ``InstallationKey``).
            file_path: Путь к уже сохранённому на диск файлу эксперимента.
            column_overrides: Пользовательские переопределения роль → колонка.
            time_column: Имя колонки времени (или ``None`` для дефолта парсера).
            unit_overrides: Исходные единицы каналов по ролям.

        Returns:
            :class:`InstallationAnalysis` с распарсенным датасетом и списком
            ``ChartSpec`` для отрисовки.

        Raises:
            NotFoundError: Если установка или чарт-билдер не зарегистрированы.
            ExcelParseError: При ошибках парсинга файла.
        """
        installation = resolve_installation(installation_key)
        profile: ChannelProfile = installation.channel_profile()
        if not profile.channels:
            raise ValidationError(
                f"Установка '{installation.label}' находится в разработке: "
                "профиль каналов и графики ещё не настроены"
            )
        dataset = self._parser.parse(
            file_path,
            profile=profile,
            column_overrides=column_overrides,
            time_column=time_column,
            unit_overrides=unit_overrides,
        )
        builder = resolve_chart_builder(installation.key.value)
        charts = builder.build(dataset)
        warnings: list[str] = []
        duplicate_time_rows_skipped = dataset.metadata.get("duplicate_time_rows_skipped", "0")
        if duplicate_time_rows_skipped not in {"", "0"}:
            warnings.append(
                "Пропущены строки с повторяющимися временными метками: "
                f"{duplicate_time_rows_skipped}. Для каждой метки оставлена первая строка."
            )
        if dataset.size > MAX_CHART_POINTS:
            warnings.append(
                f"Для отображения каждый график прорежен до {MAX_CHART_POINTS:,} "
                f"точек из {dataset.size:,}; расчёт и выбор времени используют полный набор."
            )
        return InstallationAnalysis(
            installation=installation,
            dataset=dataset,
            charts=charts,
            warnings=tuple(warnings),
        )


#: Готовый синглтон-сервис для FastAPI-зависимостей.
_DEFAULT_SERVICE: InstallationAnalysisService | None = None


def get_analysis_service() -> InstallationAnalysisService:
    """Вернуть процесс-глобальный экземпляр сервиса.

    Returns:
        Синглтон, создаваемый лениво.
    """
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = InstallationAnalysisService()
    return _DEFAULT_SERVICE


__all__ = [
    "InstallationAnalysis",
    "InstallationAnalysisService",
    "get_analysis_service",
]
