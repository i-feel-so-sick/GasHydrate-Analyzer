"""Robust tabular file reader for experiment exports.

The lab exports arrive as both Excel workbooks and CSV files. Keeping this
logic in one small module prevents endpoint inspection and parser execution
from drifting apart.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

EXCEL_SUFFIXES = {".xlsx", ".xls", ".xlsm"}
CSV_SUFFIXES = {".csv", ".txt"}


def read_tabular_file(file_path: Path, *, nrows: int | None = None) -> pd.DataFrame:
    """Read an Excel/CSV table into a DataFrame.

    CSV parsing uses delimiter sniffing and tries common Russian Windows
    encodings after UTF-8. Numeric normalization is intentionally left to the
    domain parser, because it knows which columns are numeric.
    """
    suffix = file_path.suffix.lower()
    if suffix in EXCEL_SUFFIXES:
        return pd.read_excel(file_path, nrows=nrows)
    if suffix in CSV_SUFFIXES:
        return _read_csv(file_path, nrows=nrows)
    supported = ", ".join(sorted(EXCEL_SUFFIXES | CSV_SUFFIXES))
    raise ValueError(f"Неподдерживаемый формат файла '{suffix}'. Поддерживаются: {supported}")


def _read_csv(file_path: Path, *, nrows: int | None) -> pd.DataFrame:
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
    raise ValueError(f"Не удалось прочитать CSV-файл: {file_path}")
