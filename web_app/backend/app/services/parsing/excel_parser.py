"""
Парсер Excel/CSV-файлов в ``ParsedDataset`` с привязкой к профилю установки.

Реализация построена на ``pandas``; поддерживает:

* Excel ``.xlsx``/``.xls`` и CSV ``.csv``/``.txt``;
* различные форматы timestamp (ISO, ``dd.mm.yyyy HH:MM:SS``, pandas Timestamp);
* запятую как десятичный разделитель;
* автоматическую сортировку по времени;
* нормализацию давления в ``0.1 бар`` и температуры в ``°C``;
* переопределение имён колонок относительно дефолтов профиля.

Отдельный ``DEFAULT_TIME_COLUMN = "Время"`` используется, если пользователь не
задал имя явно.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Sequence
from datetime import datetime
from numbers import Integral
from numbers import Real
from pathlib import Path
from typing import cast

import pandas as pd

from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole
from app.domain.pressure_units import convert_pressure_series
from app.domain.pressure_units import normalize_pressure_unit
from app.services.parsing.parser import DataParser
from app.services.parsing.parser import ParsedDataset
from app.services.parsing.parser import ParsedSeries
from app.services.parsing.snapshot_merge import merge_timestamp_snapshots
from app.services.parsing.table_reader import read_tabular_file
from app.services.parsing.table_reader import read_tabular_header

logger = logging.getLogger(__name__)

#: Имя колонки времени по умолчанию.
DEFAULT_TIME_COLUMN = "Время"

#: Число секунд в часе (для перевода timestamp → часы).
_SECONDS_PER_HOUR = 3600.0

#: Все ролевые датасеты хранят давление в единицах лабораторного датчика.
_CANONICAL_PRESSURE_UNIT = "0.1 бар"

_CANONICAL_TEMPERATURE_UNIT = "°C"
_ABSOLUTE_ZERO_C = -273.15
_TEMPERATURE_ROLES = frozenset(
    {
        ChannelRole.GAS_TEMPERATURE,
        ChannelRole.LIQUID_TEMPERATURE,
        ChannelRole.BOX_TEMPERATURE,
        ChannelRole.ROOM_TEMPERATURE,
        ChannelRole.TEMPERATURE_1,
        ChannelRole.TEMPERATURE_2,
        ChannelRole.TEMPERATURE_3,
        ChannelRole.TEMPERATURE_4,
        ChannelRole.TEMPERATURE_5,
        ChannelRole.TEMPERATURE_6,
    }
)
_TEMPERATURE_UNIT_ALIASES = {
    "°c": _CANONICAL_TEMPERATURE_UNIT,
    "℃": _CANONICAL_TEMPERATURE_UNIT,
    "c": _CANONICAL_TEMPERATURE_UNIT,
    "°с": _CANONICAL_TEMPERATURE_UNIT,
    "с": _CANONICAL_TEMPERATURE_UNIT,
    "celsius": _CANONICAL_TEMPERATURE_UNIT,
    "цельсий": _CANONICAL_TEMPERATURE_UNIT,
    "k": "K",
    "°k": "K",
    "к": "K",
    "кельвин": "K",
    "kelvin": "K",
    "°f": "°F",
    "℉": "°F",
    "f": "°F",
    "°ф": "°F",
    "ф": "°F",
    "fahrenheit": "°F",
    "фаренгейт": "°F",
}

#: Защита от таблиц, которые после распаковки занимают несоизмеримо больше
#: установленного лимита загружаемого файла.
_MAX_DATA_ROWS = 250_000
_MAX_DATA_COLUMNS = 256
_MAX_DATA_CELLS = 5_000_000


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
        unit_overrides: dict[ChannelRole, str] | None = None,
    ) -> ParsedDataset:
        """Распарсить Excel-файл согласно профилю каналов.

        Args:
            file_path: Путь к файлу.
            profile: Профиль каналов установки (набор ожидаемых ролей).
            column_overrides: Переопределения «роль → имя колонки» от пользователя.
            time_column: Имя колонки времени. По умолчанию :data:`DEFAULT_TIME_COLUMN`.
            unit_overrides: Единицы исходных каналов. Давление приводится к
                ``0.1 бар``, а температура — к ``°C`` до графиков и расчёта.

        Returns:
            :class:`ParsedDataset` с данными по ролям.

        Raises:
            ExcelParseError: При невозможности прочитать файл, отсутствии
                обязательных колонок или невалидных timestamp-ах.
        """
        if not file_path.exists():
            raise ExcelParseError(f"Файл не найден: {file_path}")

        resolved_time_column = (time_column or DEFAULT_TIME_COLUMN).strip()
        role_to_column = self._resolve_role_columns(profile, column_overrides)
        role_to_unit = self._resolve_role_units(profile, unit_overrides)
        self._validate_role_columns(role_to_column, resolved_time_column)

        try:
            source_columns = read_tabular_header(file_path)
        except pd.errors.EmptyDataError as exc:
            raise ExcelParseError("Файл таблицы пуст") from exc
        except pd.errors.ParserError as exc:
            raise ExcelParseError(f"Ошибка парсинга файла: {exc}") from exc
        except Exception as exc:  # pragma: no cover — защита от неизвестных форматов
            raise ExcelParseError(f"Не удалось прочитать файл: {exc}") from exc

        normalized_source_columns = self._normalize_source_column_names(source_columns)
        if len(normalized_source_columns) > _MAX_DATA_COLUMNS:
            raise ExcelParseError(
                f"Файл содержит больше {_MAX_DATA_COLUMNS} колонок; "
                "оставьте только измерительные каналы"
            )

        required_columns = self._required_columns(profile, role_to_column, resolved_time_column)
        source_column_set = set(normalized_source_columns)
        missing = required_columns - source_column_set
        if missing:
            raise ExcelParseError(f"Отсутствуют обязательные колонки: {', '.join(sorted(missing))}")

        requested_columns = set(role_to_column.values())
        requested_columns.add(resolved_time_column)
        selected_positions = [
            position
            for position, column in enumerate(normalized_source_columns)
            if column in requested_columns
        ]
        selected_source_columns = [
            normalized_source_columns[position] for position in selected_positions
        ]
        selected_column_count = len(selected_positions)
        if selected_column_count == 0:
            raise ExcelParseError("Не найдено ни одной выбранной колонки")
        max_rows_by_cells = _MAX_DATA_CELLS // selected_column_count
        read_row_limit = min(_MAX_DATA_ROWS, max_rows_by_cells)

        try:
            dataframe = read_tabular_file(
                file_path,
                nrows=read_row_limit + 1,
                usecols=selected_positions,
            )
        except pd.errors.EmptyDataError as exc:
            raise ExcelParseError("Файл таблицы пуст") from exc
        except pd.errors.ParserError as exc:
            raise ExcelParseError(f"Ошибка парсинга файла: {exc}") from exc
        except Exception as exc:  # pragma: no cover — защита от неизвестных форматов
            raise ExcelParseError(f"Не удалось прочитать файл: {exc}") from exc

        if len(dataframe) > read_row_limit:
            if read_row_limit < _MAX_DATA_ROWS:
                raise ExcelParseError(
                    f"Выбранные данные превышают лимит {_MAX_DATA_CELLS:,} ячеек "
                    f"({selected_column_count} колонок); сократите число строк или каналов"
                )
            raise ExcelParseError(
                f"Файл содержит больше {_MAX_DATA_ROWS:,} строк; "
                "разделите эксперимент или предварительно проредите данные"
            )

        dataframe = self._normalize_column_names(
            dataframe,
            source_columns=selected_source_columns,
        )

        numeric_columns = [
            column for column in role_to_column.values() if column in dataframe.columns
        ]
        cleaned = dataframe.copy()
        if cleaned.empty:
            raise ExcelParseError("Файл таблицы не содержит строк данных")

        timestamps = self._parse_timestamps(cast(pd.Series, cleaned[resolved_time_column]))
        cleaned["_parsed_time"] = timestamps
        # Validate every source update before consolidating equal timestamps;
        # otherwise a malformed final update could be hidden by keep="first".
        cleaned = self._normalize_numerics(cleaned, numeric_columns)
        try:
            cleaned, merge_stats = merge_timestamp_snapshots(
                cleaned,
                timestamp_column="_parsed_time",
                numeric_columns=numeric_columns,
            )
        except (TypeError, ValueError) as exc:
            raise ExcelParseError(f"Не удалось объединить измерения по времени: {exc}") from exc
        if cleaned.empty:
            raise ExcelParseError("После объединения временных меток не осталось полных измерений")
        if merge_stats.duplicate_rows_merged:
            logger.warning(
                "Объединено %d повторных строк в %d временных метках файла %s; "
                "для каждого канала использовано последнее корректное значение",
                merge_stats.duplicate_rows_merged,
                merge_stats.duplicate_timestamp_groups,
                file_path.name,
            )
        if merge_stats.subnormal_values_ignored or merge_stats.incomplete_timestamp_groups_dropped:
            logger.warning(
                "Проигнорировано %d служебных float32-subnormal значений в %s; "
                "исключено %d неполных временных меток",
                merge_stats.subnormal_values_ignored,
                file_path.name,
                merge_stats.incomplete_timestamp_groups_dropped,
            )

        timestamps = [_timestamp_to_datetime(value) for value in cleaned["_parsed_time"].tolist()]
        cleaned = cleaned.drop(columns=["_parsed_time"])

        try:
            hours = self._to_hours(timestamps)
        except (OverflowError, TypeError, ValueError) as exc:
            raise ExcelParseError(f"Не удалось построить временную ось: {exc}") from exc
        if any(not math.isfinite(hour) for hour in hours):
            raise ExcelParseError("Временная ось содержит NaN или бесконечность")
        timestamps_iso = tuple(ts.isoformat() for ts in timestamps)

        series: dict[ChannelRole, ParsedSeries] = {}
        for channel in profile.channels:
            column_name = role_to_column.get(channel.role)
            if column_name is None or column_name not in cleaned.columns:
                if channel.required:
                    # уже покрыто проверкой выше, но на всякий случай
                    raise ExcelParseError(f"Отсутствует обязательный канал '{channel.label}'")
                continue
            values, unit = self._normalize_series_unit(
                channel.role,
                [float(value) for value in cleaned[column_name].tolist()],
                role_to_unit[channel.role],
            )
            series[channel.role] = ParsedSeries(
                role=channel.role,
                column=column_name,
                unit=unit,
                values=tuple(values),
            )

        metadata = {
            "file_path": str(file_path),
            "total_rows": str(len(dataframe)),
            "valid_rows": str(len(cleaned)),
            "start_time": timestamps[0].strftime("%d.%m.%Y %H:%M:%S"),
            "end_time": timestamps[-1].strftime("%d.%m.%Y %H:%M:%S"),
            **merge_stats.as_metadata(),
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
        ExcelDataParser._validate_override_roles(profile, overrides, "колонок")
        resolved: dict[ChannelRole, str] = {}
        for channel in profile.channels:
            column = overrides.get(channel.role, channel.default_column).strip()
            if not column:
                raise ExcelParseError(f"Для канала '{channel.label}' задано пустое имя колонки")
            resolved[channel.role] = column
        return resolved

    @staticmethod
    def _resolve_role_units(
        profile: ChannelProfile,
        overrides: dict[ChannelRole, str] | None,
    ) -> dict[ChannelRole, str]:
        """Собрать исходные единицы каналов и проверить переопределения."""
        overrides = overrides or {}
        ExcelDataParser._validate_override_roles(profile, overrides, "единиц")
        resolved: dict[ChannelRole, str] = {}
        for channel in profile.channels:
            unit = overrides.get(channel.role, channel.default_unit).strip()
            if channel.role is ChannelRole.PRESSURE and not normalize_pressure_unit(unit):
                raise ExcelParseError(
                    f"Неизвестная единица давления '{unit}'. Укажите 0.1 бар, бар, кПа, МПа, Па, атм, psi или мм рт. ст."
                )
            if channel.role in _TEMPERATURE_ROLES and not _normalize_temperature_unit(unit):
                raise ExcelParseError(
                    f"Неизвестная единица температуры '{unit}'. Укажите °C, K или °F."
                )
            resolved[channel.role] = unit
        return resolved

    @staticmethod
    def _validate_override_roles(
        profile: ChannelProfile,
        overrides: dict[ChannelRole, str],
        label: str,
    ) -> None:
        profile_roles = set(profile.roles())
        unsupported = set(overrides) - profile_roles
        if unsupported:
            names = ", ".join(sorted(role.value for role in unsupported))
            raise ExcelParseError(f"Переопределения {label} не относятся к установке: {names}")

    @staticmethod
    def _validate_role_columns(
        role_to_column: dict[ChannelRole, str],
        time_column: str,
    ) -> None:
        if not time_column:
            raise ExcelParseError("Имя колонки времени не может быть пустым")

        column_to_role: dict[str, ChannelRole] = {}
        for role, column in role_to_column.items():
            if column == time_column:
                raise ExcelParseError(
                    f"Колонка '{column}' не может одновременно быть временем и каналом '{role.value}'"
                )
            previous = column_to_role.get(column)
            if previous is not None:
                raise ExcelParseError(
                    f"Колонка '{column}' назначена сразу двум каналам: "
                    f"'{previous.value}' и '{role.value}'"
                )
            column_to_role[column] = role

    @staticmethod
    def _normalize_source_column_names(columns: Sequence[object]) -> list[str]:
        """Normalize the raw header before pandas can mangle duplicate names."""
        if not columns:
            raise ExcelParseError("Файл таблицы не содержит строки заголовков")

        normalized: list[str] = []
        for column in columns:
            try:
                missing = bool(pd.isna(column))
            except (TypeError, ValueError):
                missing = False
            name = "" if missing else str(column).strip()
            normalized.append(name)

        if any(not column or column.casefold().startswith("unnamed:") for column in normalized):
            raise ExcelParseError("В файле есть колонка без имени")
        duplicates = sorted(column for column, count in Counter(normalized).items() if count > 1)
        if duplicates:
            raise ExcelParseError(
                "После нормализации совпали имена колонок: " + ", ".join(duplicates)
            )
        return normalized

    @staticmethod
    def _normalize_column_names(
        dataframe: pd.DataFrame,
        *,
        source_columns: Sequence[object] | None = None,
    ) -> pd.DataFrame:
        raw_columns = list(dataframe.columns) if source_columns is None else source_columns
        if len(raw_columns) != len(dataframe.columns):
            raise ExcelParseError("Число заголовков не совпадает с числом выбранных колонок")
        normalized = ExcelDataParser._normalize_source_column_names(raw_columns)
        dataframe = dataframe.copy()
        dataframe.columns = normalized
        return dataframe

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
            if pd.isna(value):
                raise ExcelParseError(f"Пустое значение времени в строке {index + 2}")
            try:
                if isinstance(value, pd.Timestamp):
                    parsed = value.to_pydatetime()
                elif isinstance(value, datetime):
                    parsed = value
                elif isinstance(value, str):
                    value = value.strip()
                    if not value:
                        raise ValueError("пустая строка")
                    parsed = _parse_timestamp_text(value)
                elif isinstance(value, Real) and not isinstance(value, bool):
                    parsed = _parse_numeric_timestamp(float(value))
                else:
                    raise TypeError(f"неподдерживаемый тип timestamp: {type(value).__name__}")
            except Exception as exc:
                raise ExcelParseError(
                    f"Не удалось распарсить время в строке {index + 2}: {value!r}: {exc}"
                ) from exc
            if pd.isna(parsed):
                raise ExcelParseError(
                    f"Не удалось распарсить время в строке {index + 2}: {value!r}"
                )
            timestamps.append(parsed)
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
        for column in dict.fromkeys(columns):
            if column in dataframe.columns:
                source = cast(pd.Series, dataframe[column])
                missing = source.isna()
                normalized = (
                    source.astype("string")
                    .str.strip()
                    .str.replace("\u00a0", "", regex=False)
                    .str.replace("\u202f", "", regex=False)
                    .str.replace(" ", "", regex=False)
                    .str.replace(",", ".", regex=False)
                )
                converted = cast(pd.Series, pd.to_numeric(normalized, errors="coerce"))
                invalid = converted.isna() & ~missing
                if invalid.any():
                    position = int(invalid.to_numpy().nonzero()[0][0])
                    row_number = ExcelDataParser._source_row_number(source, position)
                    raise ExcelParseError(
                        f"Некорректное число в колонке '{column}', строка {row_number}: "
                        f"{source.iloc[position]!r}"
                    )

                finite_or_missing = [
                    bool(is_missing) or math.isfinite(float(value))
                    for value, is_missing in zip(converted.tolist(), missing.tolist())
                ]
                if not all(finite_or_missing):
                    position = finite_or_missing.index(False)
                    row_number = ExcelDataParser._source_row_number(source, position)
                    raise ExcelParseError(
                        f"NaN или бесконечность в колонке '{column}', строка {row_number}: "
                        f"{source.iloc[position]!r}"
                    )
                dataframe[column] = converted.astype(float)
        return dataframe

    @staticmethod
    def _source_row_number(series: pd.Series, position: int) -> int:
        """Return the original spreadsheet row after sorting/filtering."""
        row_label = series.index[position]
        if isinstance(row_label, Integral) and not isinstance(row_label, bool):
            return int(row_label) + 2
        return position + 2

    @staticmethod
    def _normalize_series_unit(
        role: ChannelRole,
        values: list[float],
        source_unit: str,
    ) -> tuple[list[float], str]:
        if role in _TEMPERATURE_ROLES:
            normalized_source = _normalize_temperature_unit(source_unit)
            if not normalized_source:
                raise ExcelParseError(f"Неизвестная единица температуры '{source_unit}'")
            converted = _convert_temperature_series(values, normalized_source)
            if any(value <= _ABSOLUTE_ZERO_C for value in converted):
                raise ExcelParseError(
                    f"Температура должна быть выше абсолютного нуля ({_ABSOLUTE_ZERO_C} °C)"
                )
            return converted, _CANONICAL_TEMPERATURE_UNIT

        if role is not ChannelRole.PRESSURE:
            return values, source_unit

        normalized_source = normalize_pressure_unit(source_unit)
        if not normalized_source:
            raise ExcelParseError(f"Неизвестная единица давления '{source_unit}'")
        try:
            converted = convert_pressure_series(
                values,
                normalized_source,
                _CANONICAL_PRESSURE_UNIT,
            )
        except ValueError as exc:
            raise ExcelParseError(f"Не удалось преобразовать давление: {exc}") from exc
        if any(not math.isfinite(value) for value in converted):
            raise ExcelParseError("После преобразования давление содержит NaN или бесконечность")
        return converted, _CANONICAL_PRESSURE_UNIT

    @staticmethod
    def _to_hours(timestamps: list[datetime]) -> list[float]:
        """Перевести timestamp-ы в часы, прошедшие от первого."""
        if not timestamps:
            return []
        start = timestamps[0]
        return [(ts - start).total_seconds() / _SECONDS_PER_HOUR for ts in timestamps]


def _timestamp_to_datetime(value: object) -> datetime:
    """Преобразовать pandas/Python timestamp в ``datetime`` и отвергнуть ``NaT``."""
    if bool(pd.isna(value)):
        raise ExcelParseError("Значение времени равно NaT")
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, datetime):
        return value
    raise ExcelParseError(f"Неподдерживаемый тип timestamp: {type(value).__name__}")


def _parse_timestamp_text(value: str) -> datetime:
    """Parse ISO timestamps first, then interpret localized dates day-first.

    Calling ``pandas.to_datetime`` without an explicit policy silently treats
    ``01/02/2024`` as January 2 on some systems. Laboratory exports use the
    Russian day/month order, while true ISO values must retain year/month/day.
    """
    try:
        timestamp = pd.to_datetime(value, format="ISO8601", errors="raise")
    except (OverflowError, TypeError, ValueError):
        pass
    else:
        return _timestamp_to_datetime(timestamp)

    try:
        timestamp = pd.to_datetime(value, dayfirst=True, errors="raise")
    except (OverflowError, TypeError, ValueError) as exc:
        raise ExcelParseError(f"Неверный формат timestamp: {value!r}") from exc
    return _timestamp_to_datetime(timestamp)


def _parse_numeric_timestamp(value: float) -> datetime:
    """Parse explicit ``YYYYMMDD`` or an Excel serial date.

    Pandas otherwise interprets an arbitrary integer as nanoseconds after the
    Unix epoch, silently turning values such as ``45292`` into a date in 1970.
    Unix seconds/milliseconds are intentionally rejected because their unit
    cannot be inferred safely from a spreadsheet cell.
    """
    if not math.isfinite(value):
        raise ExcelParseError("Числовой timestamp содержит NaN или бесконечность")

    if value.is_integer():
        compact = f"{int(value):08d}"
        if len(compact) == 8:
            try:
                return datetime.strptime(compact, "%Y%m%d")
            except ValueError:
                pass

    # Excel's supported calendar ends at 9999-12-31 (serial 2,958,465).
    if 1.0 <= value <= 2_958_465.999999:
        try:
            timestamp = pd.to_datetime(value, unit="D", origin="1899-12-30")
        except (OverflowError, TypeError, ValueError) as exc:
            raise ExcelParseError(f"Некорректная серийная дата Excel: {value!r}") from exc
        return _timestamp_to_datetime(timestamp)

    raise ExcelParseError(
        f"Неоднозначный числовой timestamp {value!r}; используйте ISO-дату или серийную дату Excel"
    )


def _normalize_temperature_unit(unit: str) -> str:
    """Return the canonical spelling of a supported temperature unit."""
    normalized = " ".join(str(unit).strip().lower().split())
    return _TEMPERATURE_UNIT_ALIASES.get(normalized, "")


def _convert_temperature_series(values: list[float], source_unit: str) -> list[float]:
    """Convert Celsius, Kelvin, or Fahrenheit values to Celsius."""
    if source_unit == _CANONICAL_TEMPERATURE_UNIT:
        return values
    if source_unit == "K":
        return [value - 273.15 for value in values]
    if source_unit == "°F":
        return [(value - 32.0) * 5.0 / 9.0 for value in values]
    raise ExcelParseError(f"Неизвестная единица температуры '{source_unit}'")
