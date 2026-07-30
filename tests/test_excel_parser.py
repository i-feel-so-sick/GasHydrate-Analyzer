"""Regression tests for the shared desktop/legacy table parser."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from visualize_app.services.excel_parser import ExcelParser
from visualize_app.services.excel_parser import ExcelParserError

DATA_COLUMNS = [{"column": "Давление", "unit": "0.1 бар", "required": True}]


def _write_csv(path: Path, times: list[str], values: list[object]) -> Path:
    pd.DataFrame({"Время": times, "Давление": values}).to_csv(path, index=False)
    return path


def test_parser_accepts_iso_timestamps_and_localized_numbers(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "localized.csv",
        ["2024-01-02T00:00:00", "2024-01-03T00:00:00"],
        ["1 234,5", "1\u00a0235,5"],
    )

    result = ExcelParser.parse_file(
        path,
        time_column="Время",
        data_columns=DATA_COLUMNS,
    )

    assert result.hours == [0.0, 24.0]
    assert result.series["Давление"] == [1234.5, 1235.5]


def test_parser_keeps_day_first_for_localized_slash_dates(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "day-first.csv",
        ["01/02/2024 00:00:00", "02/02/2024 00:00:00"],
        [100.0, 99.0],
    )

    result = ExcelParser.parse_file(path, time_column="Время", data_columns=DATA_COLUMNS)

    assert result.hours == [0.0, 24.0]
    assert result.metadata["start_time"].startswith("01.02.2024")


def test_parser_reports_column_and_row_for_bad_number(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "bad-number.csv",
        ["01.01.2024 00:00:00", "01.01.2024 01:00:00"],
        [100.0, "abc"],
    )

    with pytest.raises(ExcelParserError, match="Давление.*строка 3.*abc"):
        ExcelParser.parse_file(
            path,
            time_column="Время",
            data_columns=DATA_COLUMNS,
        )


def test_parser_skips_duplicate_timestamps_and_keeps_first_row(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "duplicates.csv",
        ["01.01.2024 00:00:00", "01.01.2024 00:00:00"],
        [100.0, 99.0],
    )

    result = ExcelParser.parse_file(
        path,
        time_column="Время",
        data_columns=DATA_COLUMNS,
    )

    assert result.hours == [0.0]
    assert result.series["Давление"] == [100.0]
    assert result.metadata["duplicate_time_rows_skipped"] == "1"


def test_parser_reports_original_row_after_dropping_an_incomplete_row(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "bad-time-after-empty-row.csv",
        ["01.01.2024 00:00:00", "", "definitely-not-a-date"],
        [100.0, 99.0, 98.0],
    )

    with pytest.raises(ExcelParserError, match="строке 4"):
        ExcelParser.parse_file(
            path,
            time_column="Время",
            data_columns=DATA_COLUMNS,
        )


def test_parser_rejects_duplicate_data_column_configuration(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "duplicate-columns.csv",
        ["01.01.2024 00:00:00"],
        [100.0],
    )

    with pytest.raises(ExcelParserError, match="не должны повторяться.*Давление"):
        ExcelParser.parse_file(
            path,
            time_column="Время",
            data_columns=[*DATA_COLUMNS, {**DATA_COLUMNS[0], "unit": "бар"}],
        )


def test_parser_rejects_time_column_reused_as_data(tmp_path: Path) -> None:
    path = _write_csv(
        tmp_path / "time-as-data.csv",
        ["01.01.2024 00:00:00"],
        [100.0],
    )

    with pytest.raises(ExcelParserError, match="Столбец времени.*нельзя"):
        ExcelParser.parse_file(
            path,
            time_column="Время",
            data_columns=[{"column": "Время", "unit": "", "required": True}],
        )
