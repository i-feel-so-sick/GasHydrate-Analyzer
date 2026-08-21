"""
Excel file parsing service for experimental data.
"""

import logging
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import Dict
from typing import List
from typing import Optional
from typing import cast
from zipfile import BadZipFile
from zipfile import ZipFile

import numpy as np
import pandas as pd

from app.domain.legacy_data import ExperimentalData
from app.domain.legacy_data import normalize_data_columns
from app.domain.legacy_data import normalize_time_column
from app.services.parsing.snapshot_merge import SnapshotMergeStats
from app.services.parsing.snapshot_merge import merge_timestamp_snapshots

logger = logging.getLogger(__name__)


class ExcelParserError(Exception):
    """Custom exception for Excel parsing errors."""

    pass


class ExcelParser:
    """Service for parsing experimental data from Excel files."""

    _SECONDS_PER_HOUR = 3600
    MAX_DATA_ROWS = 250_000
    MAX_DATA_COLUMNS = 256
    MAX_DATA_CELLS = 5_000_000
    MAX_EXCEL_ARCHIVE_MEMBERS = 10_000
    MAX_EXCEL_ARCHIVE_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
    MIN_EXCEL_ARCHIVE_RATIO_CHECK_BYTES = 10 * 1024 * 1024
    MAX_EXCEL_ARCHIVE_COMPRESSION_RATIO = 250.0
    _MAX_EXCEL_SERIAL = 2_958_465.999999

    @staticmethod
    def parse_file(
        file_path: Path,
        time_column: Optional[str] = None,
        data_columns: Optional[List[Dict[str, Any]]] = None,
    ) -> ExperimentalData:
        """
        Parse Excel file and return ExperimentalData object.

        Args:
            file_path: Path to the Excel file

        Returns:
            ExperimentalData object with parsed data

        Raises:
            ExcelParserError: If file cannot be parsed or validation fails
        """
        try:
            if not file_path.exists():
                raise ExcelParserError(f"Файл не найден: {file_path}")

            source_columns = ExcelParser.read_source_columns(file_path)
            source_column_count = len(source_columns)
            max_rows_by_cells = ExcelParser.MAX_DATA_CELLS // source_column_count
            read_row_limit = min(ExcelParser.MAX_DATA_ROWS, max_rows_by_cells)

            # Read at most one row beyond the tighter row/cell limit. This
            # prevents a compressed workbook from being fully materialised
            # before its expanded table size is validated.
            df = ExcelParser._read_tabular_file(
                file_path,
                nrows=read_row_limit + 1,
            )
            df = ExcelParser.normalize_columns(df, source_columns=source_columns)
            if len(df) > read_row_limit:
                if read_row_limit < ExcelParser.MAX_DATA_ROWS:
                    raise ExcelParserError(
                        "Слишком большой объём таблицы: допускается не более "
                        f"{ExcelParser.MAX_DATA_CELLS:,} ячеек данных "
                        f"({source_column_count} колонок)"
                    )
                raise ExcelParserError(
                    "Слишком много строк: допускается не более "
                    f"{ExcelParser.MAX_DATA_ROWS} строк данных"
                )

            logger.info("Loaded tabular file %s with %d rows", file_path.name, len(df))

            time_column = normalize_time_column(time_column)
            data_columns = normalize_data_columns(data_columns)
            if not data_columns:
                raise ExcelParserError("Не задан ни один столбец данных")

            configured_names = [item["column"] for item in data_columns]
            duplicate_names = sorted(
                name for name, count in Counter(configured_names).items() if count > 1
            )
            if duplicate_names:
                raise ExcelParserError(
                    "Столбцы данных не должны повторяться: " + ", ".join(duplicate_names)
                )
            if time_column and time_column in configured_names:
                raise ExcelParserError(
                    f"Столбец времени '{time_column}' нельзя одновременно "
                    "использовать как столбец данных"
                )

            required_data_columns = [
                item["column"] for item in data_columns if bool(item.get("required", True))
            ]
            required_columns = list(required_data_columns)
            if time_column:
                required_columns = [time_column] + required_columns

            # Validate columns
            missing_columns = set(required_columns) - set(df.columns)
            if missing_columns:
                raise ExcelParserError(
                    f"Отсутствуют обязательные колонки: {', '.join(missing_columns)}"
                )

            # Keep partial measurement rows until equal timestamps have been
            # merged.  The logger writes one full snapshot after every channel
            # update, so two rows from the same second can complement each
            # other.  Only a missing timestamp is unusable at this stage.
            timestamp_columns = [time_column] if time_column else []
            df_clean = df.dropna(subset=timestamp_columns)

            if len(df_clean) == 0:
                raise ExcelParserError("Нет корректных данных после очистки")

            logger.info(f"Cleaned data: {len(df_clean)} valid rows")

            # Ensure df_clean is a standalone copy to avoid SettingWithCopyWarning
            df_clean = df_clean.copy()

            available_data_columns = [
                item["column"] for item in data_columns if item["column"] in df_clean.columns
            ]
            numeric_columns = list(available_data_columns)
            df_clean = ExcelParser._convert_numeric_columns(df_clean, numeric_columns)

            # Parse timestamps and consolidate event-driven snapshots.  Values
            # from different timestamps are never carried forward.
            merge_stats = SnapshotMergeStats()
            if time_column and time_column in df_clean.columns:
                timestamps = ExcelParser._parse_timestamps(cast(pd.Series, df_clean[time_column]))
                df_clean["_parsed_time"] = pd.to_datetime(timestamps)
                df_clean, merge_stats = merge_timestamp_snapshots(
                    df_clean,
                    timestamp_column="_parsed_time",
                    numeric_columns=numeric_columns,
                )
                if df_clean.empty:
                    raise ExcelParserError(
                        "После объединения временных меток не осталось полных измерений"
                    )
                if merge_stats.duplicate_rows_merged:
                    logger.warning(
                        "Merged %d duplicate rows across %d timestamps in %s; "
                        "used the last valid value of each channel",
                        merge_stats.duplicate_rows_merged,
                        merge_stats.duplicate_timestamp_groups,
                        file_path.name,
                    )
                if (
                    merge_stats.subnormal_values_ignored
                    or merge_stats.incomplete_timestamp_groups_dropped
                ):
                    logger.warning(
                        "Ignored %d float32-subnormal logger sentinel values in %s; "
                        "dropped %d incomplete timestamps",
                        merge_stats.subnormal_values_ignored,
                        file_path.name,
                        merge_stats.incomplete_timestamp_groups_dropped,
                    )
                timestamps = df_clean["_parsed_time"].tolist()
                df_clean = df_clean.drop(columns=["_parsed_time"])

                hours = ExcelParser._convert_to_hours(timestamps)
                time_source = "column"
            else:
                # Fallback: use index as time if no time column provided
                hours = list(range(len(df_clean)))
                timestamps = []
                time_source = "index"

            # Extract numerical data
            series: Dict[str, List[float]] = {}
            units: Dict[str, str] = {}
            missing_optional_columns: List[str] = []
            for item in data_columns:
                col_name = item["column"]
                if col_name in df_clean.columns:
                    series[col_name] = df_clean[col_name].tolist()
                    units[col_name] = item.get("unit", "")
                elif not bool(item.get("required", True)):
                    missing_optional_columns.append(col_name)

            if not series:
                raise ExcelParserError("В файле не найдено ни одного подходящего столбца данных")

            data = ExperimentalData(
                hours=[float(h) for h in hours],
                series=series,
                units=units,
                metadata={
                    "file_path": str(file_path),
                    "total_rows": str(len(df)),
                    "valid_rows": str(len(df_clean)),
                    "time_source": time_source,
                    "missing_optional_columns": ", ".join(missing_optional_columns),
                    "start_time": timestamps[0].strftime("%d.%m.%Y %H:%M:%S") if timestamps else "",
                    "end_time": timestamps[-1].strftime("%d.%m.%Y %H:%M:%S") if timestamps else "",
                    **merge_stats.as_metadata(),
                },
            )

            logger.info(f"Successfully parsed {data.size} data points")
            return data

        except pd.errors.EmptyDataError:
            raise ExcelParserError("Файл Excel пуст")
        except pd.errors.ParserError as e:
            raise ExcelParserError(f"Ошибка парсинга файла: {str(e)}")
        except ExcelParserError:
            raise
        except Exception as e:
            logger.error(f"Unexpected error parsing file: {e}", exc_info=True)
            raise ExcelParserError(f"Неожиданная ошибка: {str(e)}")

    @staticmethod
    def validate_file(
        file_path: Path,
        time_column: Optional[str] = None,
        data_columns: Optional[List[Dict[str, Any]]] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Validate Excel file without full parsing.

        Args:
            file_path: Path to the Excel file

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:
            if not file_path.exists():
                return False, "Файл не существует"

            if file_path.suffix.lower() not in [".xlsx", ".xls", ".xlsm", ".csv", ".txt"]:
                return False, "Неподдерживаемый формат файла"

            source_columns = ExcelParser.read_source_columns(file_path)
            df = ExcelParser._read_tabular_file(file_path, nrows=1)
            df = ExcelParser.normalize_columns(df, source_columns=source_columns)
            time_column = normalize_time_column(time_column)
            data_columns = normalize_data_columns(data_columns)
            if not data_columns:
                return False, "Не задан ни один столбец данных"

            configured_names = [item["column"] for item in data_columns]
            duplicate_names = sorted(
                name for name, count in Counter(configured_names).items() if count > 1
            )
            if duplicate_names:
                return (
                    False,
                    "Столбцы данных не должны повторяться: " + ", ".join(duplicate_names),
                )
            if time_column and time_column in configured_names:
                return False, "Столбец времени нельзя использовать как столбец данных"

            required_columns = [
                item["column"] for item in data_columns if bool(item.get("required", True))
            ]
            if time_column:
                required_columns = [time_column] + required_columns

            missing_columns = set(required_columns) - set(df.columns)
            if missing_columns:
                return False, f"Отсутствуют колонки: {', '.join(missing_columns)}"

            return True, None

        except Exception as e:
            return False, f"Ошибка валидации: {str(e)}"

    @staticmethod
    def _read_tabular_file(file_path: Path, nrows: int | None = None) -> pd.DataFrame:
        """Read Excel or CSV data exported from lab equipment."""
        suffix = file_path.suffix.lower()
        if suffix in {".xlsx", ".xls", ".xlsm"}:
            ExcelParser._validate_excel_archive(file_path)
            return pd.read_excel(file_path, nrows=nrows)
        if suffix in {".csv", ".txt"}:
            last_error: Exception | None = None
            for encoding in ("utf-8-sig", "utf-8", "cp1251"):
                try:
                    return pd.read_csv(
                        file_path,
                        sep=None,
                        engine="python",
                        encoding=encoding,
                        nrows=nrows,
                    )
                except UnicodeDecodeError as exc:
                    last_error = exc
            if last_error is not None:
                raise last_error
        raise ExcelParserError(f"Неподдерживаемый формат файла: {suffix}")

    @staticmethod
    def read_source_columns(file_path: Path) -> list[Any]:
        """Read the header row without pandas' duplicate-name mangling."""
        suffix = file_path.suffix.lower()
        if suffix in {".xlsx", ".xls", ".xlsm"}:
            ExcelParser._validate_excel_archive(file_path)
            raw_header = pd.read_excel(file_path, header=None, nrows=1)
        elif suffix in {".csv", ".txt"}:
            last_error: Exception | None = None
            raw_header = pd.DataFrame()
            for encoding in ("utf-8-sig", "utf-8", "cp1251"):
                try:
                    raw_header = pd.read_csv(
                        file_path,
                        sep=None,
                        engine="python",
                        encoding=encoding,
                        header=None,
                        nrows=1,
                    )
                    break
                except UnicodeDecodeError as exc:
                    last_error = exc
            else:
                if last_error is not None:
                    raise last_error
        else:
            raise ExcelParserError(f"Неподдерживаемый формат файла: {suffix}")

        if raw_header.empty:
            raise ExcelParserError("Файл не содержит строки заголовков")
        header_frame = pd.DataFrame(columns=raw_header.iloc[0].tolist())
        normalized_header = ExcelParser.normalize_columns(header_frame)
        return list(normalized_header.columns)

    @staticmethod
    def _validate_excel_archive(file_path: Path) -> None:
        """Reject oversized or implausibly compressed OOXML before extraction."""
        if file_path.suffix.lower() not in {".xlsx", ".xlsm"}:
            return

        try:
            with ZipFile(file_path) as archive:
                members = [member for member in archive.infolist() if not member.is_dir()]
        except BadZipFile as exc:
            raise ExcelParserError(
                "Файл Excel повреждён или не является корректным OOXML-архивом"
            ) from exc

        if len(members) > ExcelParser.MAX_EXCEL_ARCHIVE_MEMBERS:
            raise ExcelParserError(
                "Архив Excel содержит слишком много внутренних файлов: "
                f"{len(members):,} "
                f"(лимит {ExcelParser.MAX_EXCEL_ARCHIVE_MEMBERS:,})"
            )

        uncompressed_size = sum(member.file_size for member in members)
        if uncompressed_size > ExcelParser.MAX_EXCEL_ARCHIVE_UNCOMPRESSED_BYTES:
            limit_mb = ExcelParser.MAX_EXCEL_ARCHIVE_UNCOMPRESSED_BYTES // (1024 * 1024)
            raise ExcelParserError(
                f"Распакованный файл Excel слишком велик: допускается не более {limit_mb} МБ"
            )

        if uncompressed_size < ExcelParser.MIN_EXCEL_ARCHIVE_RATIO_CHECK_BYTES:
            return
        compressed_size = sum(member.compress_size for member in members)
        ratio = uncompressed_size / compressed_size if compressed_size else float("inf")
        if ratio > ExcelParser.MAX_EXCEL_ARCHIVE_COMPRESSION_RATIO:
            raise ExcelParserError(
                "Файл Excel имеет подозрительно высокий коэффициент сжатия "
                f"({ratio:.1f}:1); возможен повреждённый или опасный архив"
            )

    @staticmethod
    def normalize_columns(
        dataframe: pd.DataFrame,
        *,
        source_columns: list[Any] | None = None,
    ) -> pd.DataFrame:
        """Trim and validate source column names in-place.

        Both inspection and full parsing call this method so a column selected
        in the inspection response has exactly the same name during analysis.
        Empty/generated headers and names that collide after trimming are
        rejected instead of being silently mapped to a different signal.
        """
        raw_columns = list(dataframe.columns) if source_columns is None else source_columns
        column_count = len(raw_columns)
        if column_count > ExcelParser.MAX_DATA_COLUMNS:
            raise ExcelParserError(
                "Слишком много колонок: допускается не более "
                f"{ExcelParser.MAX_DATA_COLUMNS}, получено {column_count}"
            )

        normalized: list[str] = []
        empty_positions: list[int] = []
        if column_count != len(dataframe.columns):
            raise ExcelParserError("Число заголовков не совпадает с числом колонок данных")

        for position, raw_name in enumerate(raw_columns, start=1):
            if ExcelParser._is_missing_scalar(raw_name):
                name = ""
            else:
                name = str(raw_name).strip()
            if not name or name.casefold().startswith("unnamed:"):
                empty_positions.append(position)
            normalized.append(name)

        if empty_positions:
            positions = ", ".join(str(position) for position in empty_positions)
            raise ExcelParserError("Обнаружены пустые заголовки колонок в позициях: " + positions)

        duplicates = sorted(name for name, count in Counter(normalized).items() if count > 1)
        if duplicates:
            raise ExcelParserError(
                "Заголовки колонок совпадают после удаления пробелов: " + ", ".join(duplicates)
            )

        dataframe.columns = normalized
        return dataframe

    @staticmethod
    def _parse_timestamps(time_series: pd.Series) -> list[datetime]:
        """
        Parse timestamps from various formats.

        Args:
            time_series: Pandas series with time data

        Returns:
            List of datetime objects
        """
        timestamps: list[datetime] = []

        for position, (row_label, value) in enumerate(time_series.items()):
            row_number = ExcelParser._excel_row_number(row_label, position)
            try:
                if ExcelParser._is_missing_scalar(value):
                    raise ValueError("пустое значение времени")
                if isinstance(value, pd.Timestamp):
                    timestamp: Any = value
                elif isinstance(value, datetime):
                    timestamp = pd.Timestamp(value)
                elif isinstance(value, str):
                    stripped_value = value.strip()
                    if not stripped_value:
                        raise ValueError("пустое значение времени")
                    try:
                        numeric_value = float(stripped_value.replace(",", "."))
                    except ValueError:
                        try:
                            # Parse standards-based dates before enabling day-first
                            # heuristics. Otherwise an ISO date such as 2024-01-02
                            # is silently interpreted as 1 February.
                            timestamp = pd.to_datetime(stripped_value, format="ISO8601")
                        except (TypeError, ValueError):
                            timestamp = pd.to_datetime(
                                stripped_value,
                                format="mixed",
                                dayfirst=True,
                            )
                    else:
                        timestamp = ExcelParser._parse_numeric_timestamp(numeric_value)
                elif isinstance(value, (int, float, np.integer, np.floating)):
                    timestamp = ExcelParser._parse_numeric_timestamp(value)
                else:
                    raise ValueError(f"неподдерживаемый тип времени: {type(value).__name__}")
                if ExcelParser._is_missing_scalar(timestamp):
                    raise ValueError("значение времени преобразовалось в NaT")
                parsed_timestamp = pd.Timestamp(cast(Any, timestamp))
                python_timestamp = parsed_timestamp.to_pydatetime()
                if not isinstance(python_timestamp, datetime):
                    raise ValueError("значение времени не является датой")
                timestamps.append(python_timestamp)
            except Exception as e:
                logger.warning("Failed to parse timestamp at row %d: %r", row_number, value)
                raise ExcelParserError(
                    f"Не удалось распарсить время в строке {row_number}: {value}: {e}"
                )

        return timestamps

    @staticmethod
    def _parse_numeric_timestamp(value: Any) -> pd.Timestamp:
        """Parse only unambiguous numeric date encodings.

        Eight-digit integers are interpreted as ``YYYYMMDD``. Other values in
        the Excel serial range use Excel's 1899-12-30 epoch. Unix seconds and
        milliseconds are deliberately rejected because their unit cannot be
        inferred safely from a bare number.
        """
        if isinstance(value, (bool, np.bool_)):
            raise ValueError("логическое значение не является датой")
        numeric = float(value)
        if not np.isfinite(numeric):
            raise ValueError("числовая дата должна быть конечной")

        if numeric.is_integer():
            integer = int(numeric)
            integer_text = str(integer)
            if len(integer_text) == 8:
                try:
                    timestamp = pd.Timestamp(datetime.strptime(integer_text, "%Y%m%d"))
                    if ExcelParser._is_missing_scalar(timestamp):
                        raise ValueError("дата преобразовалась в NaT")
                    return cast(pd.Timestamp, timestamp)
                except ValueError as exc:
                    raise ValueError(f"некорректная дата YYYYMMDD: {integer_text}") from exc

        if 1.0 <= numeric <= ExcelParser._MAX_EXCEL_SERIAL:
            try:
                timestamp = pd.Timestamp(pd.to_datetime(numeric, unit="D", origin="1899-12-30"))
                if ExcelParser._is_missing_scalar(timestamp):
                    raise ValueError("серийная дата преобразовалась в NaT")
                return cast(pd.Timestamp, timestamp)
            except (OverflowError, TypeError, ValueError) as exc:
                raise ValueError(f"некорректная серийная дата Excel: {value}") from exc

        raise ValueError(
            "неоднозначная числовая дата; поддерживаются YYYYMMDD и "
            "серийные даты Excel (origin 1899-12-30)"
        )

    @staticmethod
    def _is_missing_scalar(value: Any) -> bool:
        """Safely test a table cell for a scalar pandas missing value."""
        try:
            missing = pd.isna(value)
            return bool(missing) if isinstance(missing, (bool, np.bool_)) else False
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _excel_row_number(row_label: Any, fallback_position: int) -> int:
        """Translate a default zero-based DataFrame index into an Excel row."""
        if isinstance(row_label, (int, np.integer)):
            return int(row_label) + 2
        return fallback_position + 2

    @staticmethod
    def _convert_numeric_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
        """
        Convert numeric columns from comma to dot decimal separator and to float.

        Args:
            df: DataFrame with numeric columns

        Returns:
            DataFrame with converted numeric columns
        """

        for col in columns:
            if col in df.columns:
                source = df[col]
                missing = source.isna()
                normalized = (
                    source.astype("string")
                    .str.strip()
                    .str.replace("\u00a0", "", regex=False)
                    .str.replace("\u202f", "", regex=False)
                    .str.replace(" ", "", regex=False)
                    .str.replace(",", ".", regex=False)
                )
                converted = pd.to_numeric(normalized, errors="coerce")
                invalid = converted.isna() & ~missing
                if bool(invalid.any()):
                    position = int(np.flatnonzero(invalid.to_numpy(dtype=bool))[0])
                    row_label: Any = df.index[position]
                    raw_value = source.iloc[position]
                    row_number = ExcelParser._excel_row_number(row_label, position)
                    raise ExcelParserError(
                        f"Некорректное число в колонке '{col}', строка {row_number}: {raw_value!r}"
                    )
                finite_or_missing = np.isfinite(converted.to_numpy(dtype=float)) | missing.to_numpy(
                    dtype=bool
                )
                if not bool(finite_or_missing.all()):
                    position = int(np.flatnonzero(~finite_or_missing)[0])
                    row_label = df.index[position]
                    raw_value = source.iloc[position]
                    row_number = ExcelParser._excel_row_number(row_label, position)
                    raise ExcelParserError(
                        f"Некорректное число в колонке '{col}', строка {row_number}: {raw_value!r}"
                    )
                df[col] = converted.astype(float)

        return df

    @staticmethod
    def _convert_to_hours(timestamps: list[datetime]) -> list[float]:
        """
        Convert timestamps to hours elapsed from the first timestamp.

        Args:
            timestamps: List of datetime objects

        Returns:
            List of hours elapsed from the first timestamp
        """
        if not timestamps:
            return []

        start_time = timestamps[0]
        hours = []

        for timestamp in timestamps:
            elapsed_seconds = (timestamp - start_time).total_seconds()
            elapsed_hours = elapsed_seconds / ExcelParser._SECONDS_PER_HOUR
            hours.append(elapsed_hours)

        return hours
