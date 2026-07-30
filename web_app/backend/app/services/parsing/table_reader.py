"""Robust tabular file reader for experiment exports.

The lab exports arrive as both Excel workbooks and CSV files. Keeping this
logic in one small module prevents endpoint inspection and parser execution
from drifting apart.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile
from zipfile import ZipFile

import pandas as pd

EXCEL_SUFFIXES = {".xlsx", ".xls", ".xlsm"}
CSV_SUFFIXES = {".csv", ".txt"}

_ZIP_EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
_MAX_ARCHIVE_MEMBERS = 10_000
_MAX_ARCHIVE_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
_MIN_RATIO_CHECK_BYTES = 10 * 1024 * 1024
_MAX_ARCHIVE_COMPRESSION_RATIO = 250.0


def read_tabular_file(
    file_path: Path,
    *,
    nrows: int | None = None,
    usecols: Sequence[int] | None = None,
) -> pd.DataFrame:
    """Read an Excel/CSV table into a DataFrame.

    CSV parsing uses delimiter sniffing and tries common Russian Windows
    encodings after UTF-8. Numeric normalization is intentionally left to the
    domain parser, because it knows which columns are numeric.
    """
    suffix = file_path.suffix.lower()
    selected_columns = list(usecols) if usecols is not None else None
    if suffix in EXCEL_SUFFIXES:
        _validate_excel_archive(file_path)
        return pd.read_excel(file_path, nrows=nrows, usecols=selected_columns)
    if suffix in CSV_SUFFIXES:
        return _read_csv(file_path, nrows=nrows, usecols=selected_columns)
    supported = ", ".join(sorted(EXCEL_SUFFIXES | CSV_SUFFIXES))
    raise ValueError(f"Неподдерживаемый формат файла '{suffix}'. Поддерживаются: {supported}")


def read_tabular_header(file_path: Path) -> list[object]:
    """Read the physical header row without pandas' duplicate-name mangling."""
    suffix = file_path.suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        _validate_excel_archive(file_path)
        header = pd.read_excel(file_path, header=None, nrows=1)
    elif suffix in CSV_SUFFIXES:
        header = _read_csv(file_path, nrows=1, header=None)
    else:
        supported = ", ".join(sorted(EXCEL_SUFFIXES | CSV_SUFFIXES))
        raise ValueError(f"Неподдерживаемый формат файла '{suffix}'. Поддерживаются: {supported}")

    if header.empty:
        return []
    return header.iloc[0].tolist()


def _read_csv(
    file_path: Path,
    *,
    nrows: int | None,
    usecols: list[int] | None = None,
    header: int | None | Literal["infer"] = "infer",
) -> pd.DataFrame:
    last_error: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return pd.read_csv(
                file_path,
                sep=None,
                engine="python",
                encoding=encoding,
                nrows=nrows,
                usecols=usecols,
                header=header,
            )
        except UnicodeDecodeError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise ValueError(f"Не удалось прочитать CSV-файл: {file_path}")


def _validate_excel_archive(file_path: Path) -> None:
    """Reject oversized or implausibly compressed OOXML before extraction."""
    if file_path.suffix.lower() not in _ZIP_EXCEL_SUFFIXES:
        return

    try:
        with ZipFile(file_path) as archive:
            members = [member for member in archive.infolist() if not member.is_dir()]
    except BadZipFile as exc:
        raise ValueError("Файл Excel повреждён или не является корректным OOXML-архивом") from exc

    if len(members) > _MAX_ARCHIVE_MEMBERS:
        raise ValueError(
            "Архив Excel содержит слишком много внутренних файлов: "
            f"{len(members):,} (лимит {_MAX_ARCHIVE_MEMBERS:,})"
        )

    uncompressed_size = sum(member.file_size for member in members)
    if uncompressed_size > _MAX_ARCHIVE_UNCOMPRESSED_BYTES:
        limit_mb = _MAX_ARCHIVE_UNCOMPRESSED_BYTES // (1024 * 1024)
        raise ValueError(
            f"Распакованный файл Excel слишком велик: допускается не более {limit_mb} МБ"
        )

    if uncompressed_size < _MIN_RATIO_CHECK_BYTES:
        return
    compressed_size = sum(member.compress_size for member in members)
    ratio = uncompressed_size / compressed_size if compressed_size else float("inf")
    if ratio > _MAX_ARCHIVE_COMPRESSION_RATIO:
        raise ValueError(
            "Файл Excel имеет подозрительно высокий коэффициент сжатия "
            f"({ratio:.1f}:1); возможен повреждённый или опасный архив"
        )
