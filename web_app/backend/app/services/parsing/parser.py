"""
Абстракция парсера данных эксперимента.

Парсер принимает файл и профиль каналов установки (``ChannelProfile``) и
возвращает ``ParsedDataset`` — набор серий с явной привязкой к логическим
ролям (давление, температура газа и т.п.) и синхронизированным списком
timestamp-ов.

Такая структура позволяет чарт-билдерам и расчётному ядру обращаться к данным
через семантические роли, а не жёсткие имена колонок.
"""

from __future__ import annotations

import math
from abc import ABC
from abc import abstractmethod
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole


@dataclass(frozen=True)
class ParsedSeries:
    """Одна временная серия с привязкой к роли канала.

    Attributes:
        role: Логическая роль канала.
        column: Исходное имя колонки в файле.
        unit: Единица измерения.
        values: Значения серии (одно значение на timestamp).
    """

    role: ChannelRole
    column: str
    unit: str
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        if any(not math.isfinite(value) for value in self.values):
            raise ValueError(f"Серия '{self.column}' содержит NaN или бесконечность")


@dataclass(frozen=True)
class ParsedDataset:
    """Результат парсинга файла под профиль установки.

    Attributes:
        timestamps_iso: ISO-timestamp каждой строки (длина = len(hours)).
        hours: Часы, прошедшие от первой строки. Используется как ось X графиков.
        series: Серии, проиндексированные по ``ChannelRole``.
        metadata: Произвольные строковые метаданные (имя файла, число строк и
            т.п.).
    """

    timestamps_iso: tuple[str, ...]
    hours: tuple[float, ...]
    series: dict[ChannelRole, ParsedSeries] = field(default_factory=dict)
    metadata: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        size = len(self.hours)
        if len(self.timestamps_iso) != size:
            raise ValueError("Число timestamp-ов не совпадает с длиной временной оси")
        if len(set(self.timestamps_iso)) != size:
            raise ValueError("В датасете есть повторяющиеся timestamp-ы")
        if any(not math.isfinite(hour) for hour in self.hours):
            raise ValueError("Временная ось содержит NaN или бесконечность")
        if any(current <= previous for previous, current in zip(self.hours, self.hours[1:])):
            raise ValueError("Временная ось должна строго возрастать")
        for parsed_series in self.series.values():
            if len(parsed_series.values) != size:
                raise ValueError(
                    f"Длина серии '{parsed_series.column}' не совпадает с временной осью"
                )

    @property
    def size(self) -> int:
        """Число строк в датасете."""
        return len(self.hours)

    def get(self, role: ChannelRole) -> ParsedSeries | None:
        """Получить серию по роли канала.

        Args:
            role: Искомая роль.

        Returns:
            ``ParsedSeries`` или ``None``, если роль отсутствует.
        """
        return self.series.get(role)

    def require(self, role: ChannelRole) -> ParsedSeries:
        """Получить серию по роли, бросив исключение, если её нет.

        Args:
            role: Искомая роль.

        Returns:
            ``ParsedSeries``.

        Raises:
            KeyError: Если серия с такой ролью отсутствует.
        """
        series = self.series.get(role)
        if series is None:
            raise KeyError(f"В датасете нет серии для роли '{role.value}'")
        return series


class DataParser(ABC):
    """Абстрактный парсер данных эксперимента."""

    @abstractmethod
    def parse(
        self,
        file_path: Path,
        profile: ChannelProfile,
        column_overrides: dict[ChannelRole, str] | None = None,
        time_column: str | None = None,
        unit_overrides: dict[ChannelRole, str] | None = None,
    ) -> ParsedDataset:
        """Распарсить файл в соответствии с профилем каналов.

        Args:
            file_path: Путь к файлу данных.
            profile: Профиль каналов установки.
            column_overrides: Опциональный маппинг роли → имя колонки,
                переопределяющий дефолты профиля (пользовательские настройки в UI).
            time_column: Имя колонки времени. Если ``None`` — используется
                имя из ``DEFAULT_TIME_COLUMN``.
            unit_overrides: Единицы исходных каналов. Парсер нормализует
                давление в ``0.1 бар``, а температуру в ``°C``.

        Returns:
            :class:`ParsedDataset` с данными, проиндексированными по ролям.
        """
