"""
Интеграционные тесты ``POST /api/transition``.

Основная цель — сквозной сценарий «загрузили файл → выбрали две точки →
получили $K_g$, $K_s$». Плюс проверка обработки ошибок (устаревший токен,
нефизичные входные данные).
"""

from __future__ import annotations

import json
from pathlib import Path

from app.main import app
from fastapi.testclient import TestClient


def _upload_and_get_token(
    client: TestClient,
    file_path: Path,
    request: dict | None = None,
) -> dict:
    """Загрузить файл для Автоклава, вернуть полный JSON ответа."""
    request_payload = request or {"installation": "autoclave"}
    with file_path.open("rb") as handle:
        response = client.post(
            "/api/installations/analyze",
            files={
                "file": (
                    file_path.name,
                    handle,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
            data={"request": json.dumps(request_payload)},
        )
    assert response.status_code == 200, response.text
    return response.json()


def _baseline_config() -> dict:
    return {
        "installation": "autoclave",
        "gas": "co2",
        "electrolyte": "none",
        "method": "gas_liquid_transition",
        "reactor_volume_m3": 1.0e-3,
        "stoichiometric_number": 6.0,
        "m_s_g": 100.0,
        "m_g_g": 10.0,
    }


def test_transition_end_to_end(autoclave_xlsx: Path) -> None:
    """Сквозной happy-path: analyze → два маркера → /api/transition."""
    with TestClient(app) as client:
        analyze = _upload_and_get_token(client, autoclave_xlsx)
        timestamps = analyze["timestamps_iso"]

        request_body = {
            "file_token": analyze["file_token"],
            "config": _baseline_config(),
            "marker_initial": {"timestamp_iso": timestamps[0]},
            "marker_final": {"timestamp_iso": timestamps[-1]},
        }
        response = client.post("/api/transition", json=request_body)

    assert response.status_code == 200, response.text
    data = response.json()

    # Базовые преобразования в СИ (§7.3)
    assert data["M_s_kg"] == 0.1
    assert data["M_g_kg"] == 0.01

    # §7.8: ΔP < 0 (давление упало)
    assert data["delta_P_Pa"] < 0
    # §7.9: ΔT > 0 (раствор охлаждался)
    assert data["delta_T_K"] > 0

    # $K_g$ и $K_s$ должны быть положительными в штатном сценарии падения P/T.
    assert isinstance(data["K_g_percent"], (int, float))
    assert isinstance(data["K_s_percent"], (int, float))
    assert data["delta_m_kg"] > 0
    assert data["K_g_percent"] > 0
    assert data["K_s_percent"] > 0

    # $V_g > 0$: раствор не занял весь реактор.
    assert data["V_g_m3"] > 0
    # $V_s$ рассчитан через плотность раствора (=1000 кг/м³ для чистой воды)
    assert data["V_s_m3"] == 1.0e-4

    # $K$ — безразмерный коэффициент (§7.14).
    assert 0.0 < data["K_coef"] < 1.0

    # Состав результата включает все ключи §7
    for key in (
        "V_s_m3",
        "V_g_m3",
        "delta_m_kg",
        "K_coef",
        "m_h_kg",
    ):
        assert key in data


def test_transition_returns_404_for_unknown_token() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/transition",
            json={
                "file_token": "nonexistent-token",
                "config": _baseline_config(),
                "marker_initial": {"timestamp_iso": "2024-01-01T12:00:00"},
                "marker_final": {"timestamp_iso": "2024-01-01T12:59:00"},
            },
        )
    assert response.status_code == 404


def test_transition_rejects_reversed_markers(autoclave_xlsx: Path) -> None:
    """Если конец выбран раньше начала — получаем 400."""
    with TestClient(app) as client:
        analyze = _upload_and_get_token(client, autoclave_xlsx)
        timestamps = analyze["timestamps_iso"]

        # Меняем местами: «начало» — позже «конца»
        request_body = {
            "file_token": analyze["file_token"],
            "config": _baseline_config(),
            "marker_initial": {"timestamp_iso": timestamps[-1]},
            "marker_final": {"timestamp_iso": timestamps[0]},
        }
        response = client.post("/api/transition", json=request_body)

    assert response.status_code == 400
    assert "Маркер конца" in response.json()["detail"]


def test_transition_requires_mandatory_fields(autoclave_xlsx: Path) -> None:
    """Если в конфиге не задан ``m_s_g`` — отвечаем 400 ValidationError."""
    with TestClient(app) as client:
        analyze = _upload_and_get_token(client, autoclave_xlsx)
        timestamps = analyze["timestamps_iso"]

        config = _baseline_config()
        del config["m_s_g"]

        request_body = {
            "file_token": analyze["file_token"],
            "config": config,
            "marker_initial": {"timestamp_iso": timestamps[0]},
            "marker_final": {"timestamp_iso": timestamps[-1]},
        }
        response = client.post("/api/transition", json=request_body)

    assert response.status_code == 400
    assert "m_s_g" in response.json()["detail"]


def test_transition_uses_file_values_not_payload(autoclave_xlsx: Path) -> None:
    """Сервер должен брать P/T из файла, а не из клиентских значений в маркере."""
    with TestClient(app) as client:
        analyze = _upload_and_get_token(client, autoclave_xlsx)
        timestamps = analyze["timestamps_iso"]

        request_body = {
            "file_token": analyze["file_token"],
            "config": _baseline_config(),
            "marker_initial": {
                "timestamp_iso": timestamps[0],
                # Намеренно бредовые значения — должны игнорироваться
                "pressure_kpa": -99999.0,
                "temperature_c": 99999.0,
            },
            "marker_final": {
                "timestamp_iso": timestamps[-1],
                "pressure_kpa": 99999.0,
                "temperature_c": -273.0,
            },
        }
        response = client.post("/api/transition", json=request_body)

    assert response.status_code == 200, response.text
    data = response.json()
    # P_ini_Pa = 300 ед. датчика * 10000 = 3 000 000 Па (взято из файла, а не из payload)
    assert data["P_ini_Pa"] == 3_000_000.0
    # T_ini_K = 20 °C + 273.15 = 293.15 К
    assert data["T_ini_K"] == 293.15


def test_transition_reuses_column_overrides_from_analyze(autoclave_xlsx: Path) -> None:
    """Маппинг колонок, выбранный на /analyze, должен применяться и в /transition."""
    import pandas as pd

    dataframe = pd.read_excel(autoclave_xlsx)
    dataframe = dataframe.rename(columns={"Давление": "P, 0.1 бар"})
    patched = autoclave_xlsx.with_name("autoclave_pressure_override.xlsx")
    dataframe.to_excel(patched, index=False)

    with TestClient(app) as client:
        analyze = _upload_and_get_token(
            client,
            patched,
            {
                "installation": "autoclave",
                "column_overrides": {"pressure": "P, 0.1 бар"},
            },
        )
        timestamps = analyze["timestamps_iso"]
        response = client.post(
            "/api/transition",
            json={
                "file_token": analyze["file_token"],
                "config": _baseline_config(),
                "marker_initial": {"timestamp_iso": timestamps[0]},
                "marker_final": {"timestamp_iso": timestamps[-1]},
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["P_ini_Pa"] == 3_000_000.0
