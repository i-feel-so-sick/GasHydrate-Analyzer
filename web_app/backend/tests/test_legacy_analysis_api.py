"""Regression tests for the generic (legacy) inspect/analyze workflow."""

from __future__ import annotations

import json
from datetime import datetime
from datetime import timedelta
from io import BytesIO

import pandas as pd
import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from httpx import Response

import app.main as main_module
from app.infrastructure.uploads import UploadValidationError
from app.infrastructure.uploads import read_upload_limited
from app.main import app


def _csv_bytes(columns: dict[str, list[object]]) -> bytes:
    return pd.DataFrame(columns).to_csv(index=False).encode()


def _setup(
    data_columns: list[dict[str, object]],
    *,
    pressure_coefficient: float = 1.0,
) -> dict[str, object]:
    return {
        "name": "Test",
        "pressure_unit": "0.1 бар",
        "pressure_coefficient": pressure_coefficient,
        "vessel_volume_ml": 150.0,
        "water_volume_ml": 100.0,
        "time_column": "Время",
        "data_columns": data_columns,
    }


def _post_analyze(
    content: bytes,
    setup: dict[str, object],
    *,
    downsample: int = 1,
    marker_style: str = "o",
) -> Response:
    plot_settings = {
        "show_markers": True,
        "marker_style": marker_style,
        "signal_downsample_factor": downsample,
    }
    with TestClient(app) as client:
        return client.post(
            "/api/analyze",
            files={"file": ("dataset.csv", content, "text/csv")},
            data={
                "setup": json.dumps(setup, ensure_ascii=False),
                "plot_settings": json.dumps(plot_settings, ensure_ascii=False),
            },
        )


def test_inspect_does_not_suggest_free_form_text_as_required_numeric() -> None:
    content = _csv_bytes(
        {
            "Время": ["01.01.2024 00:00:00", "01.01.2024 00:01:00"],
            "Давление": [100.0, 99.0],
            "Комментарий": ["старт", "стабильно"],
        }
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/files/inspect",
            files={"file": ("dataset.csv", content, "text/csv")},
        )

    assert response.status_code == 200, response.text
    suggested = response.json()["suggested_data_columns"]
    assert [item["column"] for item in suggested] == ["Давление"]


def test_generic_analysis_survives_when_co2_columns_are_not_identifiable() -> None:
    content = _csv_bytes(
        {
            "Время": ["01.01.2024 00:00:00", "01.01.2024 00:01:00"],
            "P": [100.0, 99.0],
            "T": [20.0, 19.5],
        }
    )
    setup = _setup(
        [
            {"column": "P", "unit": "0.1 бар", "required": True},
            {"column": "T", "unit": "°C", "required": True},
        ]
    )

    response = _post_analyze(content, setup)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["data_charts"]) == 2
    assert payload["solubility_charts"] == []
    assert any("пропущен" in warning for warning in payload["warnings"])


def test_analysis_reports_snapshot_merge_and_sentinel_filtering() -> None:
    sentinel = 5.04467447156934e-44
    content = _csv_bytes(
        {
            "Время": [
                "01.01.2024 00:00:00",
                "01.01.2024 00:00:00",
                "01.01.2024 00:00:01",
                "01.01.2024 00:00:02",
            ],
            "P": [sentinel, 100.0, sentinel, 99.0],
        }
    )
    setup = _setup([{"column": "P", "unit": "0.1 бар", "required": True}])

    response = _post_analyze(content, setup)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["row_count"] == 2
    assert payload["metadata"]["duplicate_time_rows_merged"] == "1"
    assert payload["metadata"]["subnormal_sensor_values_ignored"] == "2"
    assert payload["metadata"]["incomplete_timestamp_groups_dropped"] == "1"
    assert any("последнее корректное значение" in warning for warning in payload["warnings"])
    assert any("не интерполировались" in warning for warning in payload["warnings"])


def test_pressure_coefficient_is_shared_by_data_and_solubility_charts() -> None:
    start = datetime(2024, 1, 1)
    content = _csv_bytes(
        {
            "Время": [start + timedelta(minutes=index) for index in range(3)],
            "Давление": [100.0, 99.0, 98.0],
            "ТемператураЖидкости": [20.0, 19.5, 19.0],
        }
    )
    setup = _setup(
        [
            {"column": "Давление", "unit": "0.1 бар", "required": True},
            {
                "column": "ТемператураЖидкости",
                "unit": "°C",
                "required": True,
            },
        ],
        pressure_coefficient=2.0,
    )

    response = _post_analyze(content, setup)

    assert response.status_code == 200, response.text
    payload = response.json()
    pressure_data = next(chart for chart in payload["data_charts"] if chart["id"] == "Давление")
    pressure_solubility = next(
        chart for chart in payload["solubility_charts"] if chart["id"] == "pressure"
    )
    assert pressure_data["traces"][0]["y"][0] == pytest.approx(20.0)
    assert pressure_solubility["traces"][0]["y"][0] == pytest.approx(20.0)


def test_unified_hover_displays_time_once_with_hours() -> None:
    start = datetime(2024, 1, 1)
    content = _csv_bytes(
        {
            "Время": [start, start + timedelta(minutes=1)],
            "Давление": [100.0, 99.0],
            "ТемператураЖидкости": [20.0, 19.5],
        }
    )
    setup = _setup(
        [
            {"column": "Давление", "unit": "0.1 бар", "required": True},
            {
                "column": "ТемператураЖидкости",
                "unit": "°C",
                "required": True,
            },
        ]
    )

    response = _post_analyze(content, setup)

    assert response.status_code == 200, response.text
    payload = response.json()
    charts = [*payload["data_charts"], *payload["solubility_charts"]]
    for chart in charts:
        assert chart["layout"]["xaxis"]["unifiedhovertitle"] == {"text": "Время: %{x:.3f} ч"}
        for trace in chart["traces"]:
            if "hovertemplate" in trace:
                assert "Время:" not in trace["hovertemplate"]


def test_large_legacy_dataset_still_calculates_solubility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Физический расчёт не зависит от лимита точек для отображения графиков."""
    row_count = 10_001
    start = datetime(2024, 1, 1)
    content = _csv_bytes(
        {
            "Время": [start + timedelta(minutes=index) for index in range(row_count)],
            "Давление": [100.0] * row_count,
            "ТемператураЖидкости": [20.0] * row_count,
        }
    )
    setup = _setup(
        [
            {"column": "Давление", "unit": "0.1 бар", "required": True},
            {
                "column": "ТемператураЖидкости",
                "unit": "°C",
                "required": True,
            },
        ]
    )
    observed_sizes: list[int] = []

    def fake_analyze_solubility(data, **_kwargs):
        observed_sizes.append(data.size)
        return object()

    monkeypatch.setattr(main_module, "analyze_solubility", fake_analyze_solubility)
    monkeypatch.setattr(main_module, "result_summary", lambda _result: {})
    monkeypatch.setattr(main_module, "build_solubility_charts", lambda _result: [])

    response = _post_analyze(content, setup)

    assert response.status_code == 200, response.text
    assert observed_sizes == [row_count]
    assert not any("безопасный лимит" in warning for warning in response.json()["warnings"])


def test_downsampling_keeps_original_row_count_and_applies_marker_style() -> None:
    start = datetime(2024, 1, 1)
    content = _csv_bytes(
        {
            "Время": [start + timedelta(minutes=index) for index in range(5)],
            "P": [100.0, 99.0, 98.0, 97.0, 96.0],
        }
    )
    setup = _setup([{"column": "P", "unit": "0.1 бар", "required": True}])

    response = _post_analyze(content, setup, downsample=2, marker_style="D")

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["row_count"] == 5
    trace = payload["data_charts"][0]["traces"][0]
    assert len(trace["x"]) == 3
    assert trace["marker"]["symbol"] == "diamond"


def test_upload_rejects_empty_and_unsupported_files() -> None:
    with TestClient(app) as client:
        empty = client.post(
            "/api/files/inspect",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        unsupported = client.post(
            "/api/files/inspect",
            files={"file": ("dataset.exe", b"not a table", "application/octet-stream")},
        )

    assert empty.status_code == 400
    assert "пуст" in empty.json()["detail"].lower()
    assert unsupported.status_code == 400
    assert "неподдерживаемый" in unsupported.json()["detail"].lower()


def test_upload_reader_stops_at_configured_limit() -> None:
    upload = UploadFile(file=BytesIO(b"12345"), filename="dataset.csv")

    with pytest.raises(UploadValidationError, match="слишком большой"):
        read_upload_limited(upload, max_bytes=4)


@pytest.mark.parametrize(
    ("setup_unit", "display_unit"),
    [
        ("rankine", "бар"),
        ("0.1 бар", "rankine"),
    ],
)
def test_legacy_analysis_rejects_unknown_pressure_units_before_parsing(
    setup_unit: str,
    display_unit: str,
) -> None:
    setup = _setup([{"column": "P", "unit": "0.1 бар", "required": True}])
    setup["pressure_unit"] = setup_unit
    content = _csv_bytes(
        {
            "Время": ["01.01.2024 00:00:00"],
            "P": [100.0],
        }
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/analyze",
            files={"file": ("dataset.csv", content, "text/csv")},
            data={
                "setup": json.dumps(setup, ensure_ascii=False),
                "plot_settings": json.dumps(
                    {"pressure_display_unit": display_unit},
                    ensure_ascii=False,
                ),
            },
        )

    assert response.status_code == 422
    assert "единиц" in response.json()["detail"].lower()
