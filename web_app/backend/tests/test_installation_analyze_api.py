"""
Интеграционные тесты ``POST /api/installations/analyze``.

Проверяем:

* эндпоинт принимает multipart с файлом + JSON-параметрами;
* возвращает ролевые графики §5.1 для Автоклава;
* выдаёт непустой ``file_token`` и корректные synced timestamps;
* 404 на неизвестном ключе установки, 422 на битом JSON.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _post_analyze(client: TestClient, file_path: Path, request: dict) -> object:
    """Маленькая обёртка для upload-тестов."""
    with file_path.open("rb") as handle:
        return client.post(
            "/api/installations/analyze",
            files={
                "file": (
                    file_path.name,
                    handle,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"request": json.dumps(request)},
        )


def test_analyze_autoclave_returns_three_role_charts(autoclave_xlsx: Path) -> None:
    with TestClient(app) as client:
        response = _post_analyze(client, autoclave_xlsx, {"installation": "autoclave"})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["installation_key"] == "autoclave"
    assert data["installation_label"] == "Автоклав"
    assert data["row_count"] == 60
    assert "file_path" not in data["metadata"]
    assert len(data["timestamps_iso"]) == 60
    assert len(data["hours"]) == 60
    assert data["hours"][0] == 0.0

    roles = {chart["role"] for chart in data["charts"]}
    assert roles == {"pressure", "gas_temperature", "liquid_temperature"}

    pressure_chart = next(chart for chart in data["charts"] if chart["role"] == "pressure")
    pressure_trace = pressure_chart["traces"][0]
    assert pressure_chart["layout"]["yaxis"]["title"] == "Давление (бар)"
    assert pressure_trace["y"][0] == pytest.approx(30.0)
    assert pressure_trace["y"][-1] == pytest.approx(25.0)
    assert "бар" in pressure_trace["hovertemplate"]
    assert "Час:" not in pressure_trace["hovertemplate"]
    assert "Время:" not in pressure_trace["hovertemplate"]
    assert pressure_chart["layout"]["xaxis"]["unifiedhovertitle"] == {"text": "Время: %{x:.3f} ч"}


def test_analyze_returns_reusable_file_token(autoclave_xlsx: Path) -> None:
    with TestClient(app) as client:
        response = _post_analyze(client, autoclave_xlsx, {"installation": "autoclave"})
    data = response.json()
    assert isinstance(data["file_token"], str)
    assert len(data["file_token"]) >= 16


def test_analyze_reports_merged_snapshots_and_unfilled_sensor_gap(
    autoclave_xlsx: Path,
) -> None:
    import pandas as pd

    sentinel = 5.04467447156934e-44
    dataframe = pd.DataFrame(
        {
            "Время": [
                "01.01.2024 00:00:00",
                "01.01.2024 00:00:00",
                "01.01.2024 00:00:01",
                "01.01.2024 00:00:02",
            ],
            "Давление": [sentinel, 300.0, sentinel, 290.0],
            "ТемператураГаза": [sentinel, 20.0, 20.0, 19.0],
            "ТемператураЖидкости": [sentinel, 19.0, 19.0, 18.0],
        }
    )
    path = autoclave_xlsx.with_name("snapshot-quality.xlsx")
    dataframe.to_excel(path, index=False)

    with TestClient(app) as client:
        response = _post_analyze(client, path, {"installation": "autoclave"})

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["row_count"] == 2
    assert data["hours"] == pytest.approx([0.0, 2.0 / 3600.0])
    assert data["metadata"]["duplicate_time_rows_merged"] == "1"
    assert data["metadata"]["subnormal_sensor_values_ignored"] == "4"
    assert data["metadata"]["incomplete_timestamp_groups_dropped"] == "1"
    assert any("последнее корректное значение" in warning for warning in data["warnings"])
    assert any("не интерполировались" in warning for warning in data["warnings"])


def test_analyze_rejects_unknown_installation(autoclave_xlsx: Path) -> None:
    with TestClient(app) as client:
        response = _post_analyze(client, autoclave_xlsx, {"installation": "unknown_setup"})
    assert response.status_code == 404
    assert "не зарегистрирована" in response.json()["detail"]


def test_analyze_rejects_malformed_request_json(autoclave_xlsx: Path) -> None:
    with TestClient(app) as client, autoclave_xlsx.open("rb") as handle:
        response = client.post(
            "/api/installations/analyze",
            files={
                "file": (
                    autoclave_xlsx.name,
                    handle,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"request": "{not json"},
        )
    assert response.status_code == 422


def test_analyze_supports_column_overrides(autoclave_xlsx: Path) -> None:
    """Если пользователь переименовал колонку, override должен работать."""
    # Читаем и сохраняем файл с альтернативным именем давления.
    import pandas as pd

    dataframe = pd.read_excel(autoclave_xlsx)
    dataframe = dataframe.rename(columns={"Давление": "P, 0.1 бар"})
    patched = autoclave_xlsx.with_name("autoclave_patched.xlsx")
    dataframe.to_excel(patched, index=False)

    with TestClient(app) as client:
        response = _post_analyze(
            client,
            patched,
            {
                "installation": "autoclave",
                "column_overrides": {"pressure": "P, 0.1 бар"},
            },
        )
    assert response.status_code == 200, response.text
    data = response.json()
    roles = {chart["role"] for chart in data["charts"]}
    assert "pressure" in roles


def test_analyze_accepts_csv_exports(autoclave_xlsx: Path) -> None:
    """Лабораторные CSV-выгрузки должны проходить тот же role-based pipeline."""
    import pandas as pd

    dataframe = pd.read_excel(autoclave_xlsx)
    csv_path = autoclave_xlsx.with_suffix(".csv")
    dataframe.to_csv(csv_path, index=False)

    with TestClient(app) as client:
        response = _post_analyze(client, csv_path, {"installation": "autoclave"})

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["row_count"] == 60
    assert {chart["role"] for chart in data["charts"]} == {
        "pressure",
        "gas_temperature",
        "liquid_temperature",
    }
