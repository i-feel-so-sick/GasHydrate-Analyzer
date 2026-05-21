"""
Парсер Excel/CSV-файлов в ``ParsedDataset`` с привязкой к профилю установки.

Реализация построена на ``pandas``; поддерживает:

* Excel ``.xlsx``/``.xls`` и CSV ``.csv``/``.txt``;
* различные форматы timestamp (ISO, ``dd.mm.yyyy HH:MM:SS``, pandas Timestamp);
* запятую как десятичный разделитель;
* автоматическую сортировку по времени;
* переопределение имён колонок относительно дефолтов профиля.

Отдельный ``DEFAULT_TIME_COLUMN = "Время"`` используется, если пользователь не
задал имя явно.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import cast

import pandas as pd

from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole

from .parser import DataParser
from .parser import ParsedDataset
from .parser import ParsedSeries
from .table_reader import read_tabular_file

logger = logging.getLogger(__name__)

#: Имя колонки времени по умолчанию.
DEFAULT_TIME_COLUMN = "Время"

#: Число секунд в часе (для перевода timestamp → часы).
_SECONDS_PER_HOUR = 3600.0


class ExcelParseError(Exception):
    """Ошибка парсинга табличного файла."""


class ExcelDataParser(DataParser):
    """Парсер табличных ``.xlsx``/``.xls``/``.csv`` файлов."""

    def parse(
        self,
        file_path: Path,
        profile: ChannelProfile,
        column_overrides: dict[ChannelRole, str] | None = None,
        time_column: str | None = None,
    ) -> ParsedDataset:
        """Распарсить Excel-файл согласно профилю каналов.

        Args:
            file_path: Путь к файлу.
            profile: Профиль каналов установки (набор ожидаемых ролей).
            column_overrides: Переопределения «роль → имя колонки» от пользователя.
            time_column: Имя колонки времени. По умолчанию :data:`DEFAULT_TIME_COLUMN`.

        Returns:
            :class:`ParsedDataset` с данными по ролям.

        Raises:
            ExcelParseError: При невозможности прочитать файл, отсутствии
                обязательных колонок или невалидных timestamp-ах.
        """
        if not file_path.exists():
            raise ExcelParseError(f"Файл не найден: {file_path}")

        resolved_time_column = time_column or DEFAULT_TIME_COLUMN
        role_to_column = self._resolve_role_columns(profile, column_overrides)

        try:
            dataframe = read_tabular_file(file_path)
        except pd.errors.EmptyDataError as exc:
            raise ExcelParseError("Файл таблицы пуст") from exc
        except pd.errors.ParserError as exc:
            raise ExcelParseError(f"Ошибка парсинга файла: {exc}") from exc
        except Exception as exc:  # pragma: no cover — защита от неизвестных форматов
            raise ExcelParseError(f"Не удалось прочитать файл: {exc}") from exc

        required_columns = self._required_columns(profile, role_to_column, resolved_time_column)
        missing = required_columns - set(dataframe.columns)
        if missing:
            raise ExcelParseError(f"Отсутствуют обязательные колонки: {', '.join(sorted(missing))}")

        numeric_columns = [
            column for column in role_to_column.values() if column in dataframe.columns
        ]
        cleaned = dataframe.dropna(subset=list(required_columns)).copy()
        if cleaned.empty:
            raise ExcelParseError("Нет корректных данных после очистки")

        timestamps = self._parse_timestamps(cast(pd.Series, cleaned[resolved_time_column]))
        cleaned["_parsed_time"] = pd.to_datetime(timestamps)
        cleaned = cleaned.sort_values("_parsed_time")
        timestamps = [ts.to_pydatetime() for ts in cleaned["_parsed_time"].tolist()]
        cleaned = cleaned.drop(columns=["_parsed_time"])

        cleaned = self._normalize_numerics(cleaned, numeric_columns)

        hours = self._to_hours(timestamps)
        timestamps_iso = tuple(ts.isoformat() for ts in timestamps)

        series: dict[ChannelRole, ParsedSeries] = {}
        for channel in profile.channels:
            column_name = role_to_column.get(channel.role)
            if column_name is None or column_name not in cleaned.columns:
                if channel.required:
                    # уже покрыто проверкой выше, но на всякий случай
                    raise ExcelParseError(f"Отсутствует обязательный канал '{channel.label}'")
                continue
            values = tuple(float(value) for value in cleaned[column_name].tolist())
            series[channel.role] = ParsedSeries(
                role=channel.role,
                column=column_name,
                unit=channel.default_unit,
                values=values,
            )

        metadata = {
            "file_path": str(file_path),
            "total_rows": str(len(dataframe)),
            "valid_rows": str(len(cleaned)),
            "start_time": timestamps[0].strftime("%d.%m.%Y %H:%M:%S"),
            "end_time": timestamps[-1].strftime("%d.%m.%Y %H:%M:%S"),
        }

        logger.info(
            "Распарсили файл %s: %d строк, %d каналов",
            file_path.name,
            len(cleaned),
            len(series),
        )

        return ParsedDataset(
            timestamps_iso=timestamps_iso,
            hours=tuple(hours),
            series=series,
            metadata=metadata,
        )

    @staticmethod
    def _resolve_role_columns(
        profile: ChannelProfile,
        overrides: dict[ChannelRole, str] | None,
    ) -> dict[ChannelRole, str]:
        """Собрать итоговый маппинг роли → имени колонки.

        Args:
            profile: Профиль установки.
            overrides: Пользовательские переопределения.

        Returns:
            Словарь с итоговым маппингом.
        """
        overrides = overrides or {}
        resolved: dict[ChannelRole, str] = {}
        for channel in profile.channels:
            resolved[channel.role] = overrides.get(channel.role, channel.default_column)
        return resolved

    @staticmethod
    def _required_columns(
        profile: ChannelProfile,
        role_to_column: dict[ChannelRole, str],
        time_column: str,
    ) -> set[str]:
        """Вернуть множество имён колонок, которые обязательно должны быть в файле."""
        required = {time_column}
        for channel in profile.channels:
            if channel.required:
                required.add(role_to_column[channel.role])
        return required

    @staticmethod
    def _parse_timestamps(series: pd.Series) -> list[datetime]:
        """Парсинг timestamp-ов с поддержкой нескольких форматов.

        Args:
            series: Pandas Series со значениями времени.

        Returns:
            Список ``datetime``.

        Raises:
            ExcelParseError: Если значение не удалось распознать.
        """
        timestamps: list[datetime] = []
        for index, value in enumerate(series):
            try:
                if isinstance(value, datetime):
                    timestamps.append(value)
                elif isinstance(value, pd.Timestamp):
                    timestamps.append(value.to_pydatetime())
                elif isinstance(value, str):
                    try:
                        parsed = pd.to_datetime(value, format="%d.%m.%Y %H:%M:%S")
                    except (ValueError, TypeError):
                        parsed = pd.to_datetime(value)
                    timestamps.append(parsed.to_pydatetime())
                else:
                    parsed = pd.to_datetime(value)
                    timestamps.append(parsed.to_pydatetime())
            except Exception as exc:
                raise ExcelParseError(
                    f"Не удалось распарсить время в строке {index + 2}: {value!r}: {exc}"
                ) from exc
        return timestamps

    @staticmethod
    def _normalize_numerics(dataframe: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
        """Заменить «,» на «.» и привести колонки к float.

        Args:
            dataframe: Исходный DataFrame.
            columns: Имена числовых колонок.

        Returns:
            DataFrame с приведёнными к float колонками.
        """
        for column in columns:
            if column in dataframe.columns:
                dataframe[column] = (
                    dataframe[column].astype(str).str.replace(",", ".", regex=False).astype(float)
                )
        return dataframe

    @staticmethod
    def _to_hours(timestamps: list[datetime]) -> list[float]:
        """Перевести timestamp-ы в часы, прошедшие от первого."""
        if not timestamps:
            return []
        start = timestamps[0]
        return [(ts - start).total_seconds() / _SECONDS_PER_HOUR for ts in timestamps]
