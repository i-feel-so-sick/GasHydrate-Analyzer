"""Регрессии ролевого парсера и контракта ``analyze → transition``."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError as PydanticValidationError

from app.api import analyze as analyze_api
from app.api import transition as transition_api
from app.domain.channel import ChannelRole
from app.domain.errors import ValidationError as DomainValidationError
from app.domain.gas import resolve_gas
from app.domain.installation import Autoclave
from app.domain.solution import PureWater
from app.domain.transition import TransitionInputs
from app.domain.transition import compute_transition
from app.infrastructure.file_cache import FileCache
from app.infrastructure.uploads import UploadTooLargeError
from app.main import app
from app.schemas.transition import TransitionRequest
from app.services.parsing import excel_parser as excel_parser_module
from app.services.parsing.excel_parser import ExcelDataParser
from app.services.parsing.excel_parser import ExcelParseError
from app.services.parsing.legacy_parser import ExcelParser as LegacyExcelParser


def _write_autoclave_csv(tmp_path: Path, *, pressure_final: str = "250") -> Path:
    path = tmp_path / "autoclave.csv"
    path.write_text(
        "Время;Давление;ТемператураГаза;ТемператураЖидкости\n"
        "2024-01-01 00:00:00;300;20;19\n"
        f"2024-01-01 01:00:00;{pressure_final};10;9\n",
        encoding="utf-8",
    )
    return path


def _parse(
    path: Path,
    *,
    column_overrides: dict[ChannelRole, str] | None = None,
    time_column: str | None = None,
    unit_overrides: dict[ChannelRole, str] | None = None,
):
    return ExcelDataParser().parse(
        path,
        profile=Autoclave().channel_profile(),
        column_overrides=column_overrides,
        time_column=time_column,
        unit_overrides=unit_overrides,
    )


@pytest.mark.parametrize("bad_value", ["abc", "inf", "-inf"])
def test_parser_rejects_bad_or_non_finite_numeric(
    tmp_path: Path,
    bad_value: str,
) -> None:
    path = _write_autoclave_csv(tmp_path, pressure_final=bad_value)

    with pytest.raises(ExcelParseError, match="число|NaN|бесконечность"):
        _parse(path)


def test_parser_rejects_nat_timestamp(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe.loc[1, "Время"] = "NaT"
    dataframe.to_csv(path, sep=";", index=False)

    with pytest.raises(ExcelParseError, match="времени|NaT"):
        _parse(path)


def test_parser_merges_duplicate_timestamps_and_keeps_last_snapshot(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe.loc[1, "Время"] = dataframe.loc[0, "Время"]
    dataframe.to_csv(path, sep=";", index=False)

    result = _parse(path)

    assert result.size == 1
    assert result.require(ChannelRole.PRESSURE).values == (250.0,)
    assert result.metadata["duplicate_time_rows_merged"] == "1"
    assert result.metadata["duplicate_timestamp_groups_merged"] == "1"


def test_both_parsers_merge_event_driven_channel_updates_last_valid(
    tmp_path: Path,
) -> None:
    sentinel = 5.04467447156934e-44
    timestamps = [
        "2024-01-01 00:00:00",
        "2024-01-01 00:00:00",
        "2024-01-01 00:00:00",
        "2024-01-01 00:00:00",
        "2024-01-01 00:00:01",
    ]
    dataframe = pd.DataFrame(
        {
            "Время": timestamps,
            "Давление": [sentinel, 300.0, 300.0, 300.0, 290.0],
            "ТемператураГаза": [sentinel, sentinel, 20.0, 20.0, 0.0],
            "ТемператураЖидкости": [sentinel, sentinel, sentinel, 19.0, 18.0],
        }
    )
    path = tmp_path / "event-snapshots.csv"
    dataframe.to_csv(path, sep=";", index=False)

    role_result = _parse(path)
    legacy_result = LegacyExcelParser.parse_file(
        path,
        time_column="Время",
        data_columns=[
            {"column": "Давление", "unit": "0.1 бар", "required": True},
            {"column": "ТемператураГаза", "unit": "°C", "required": True},
            {"column": "ТемператураЖидкости", "unit": "°C", "required": True},
        ],
    )

    assert role_result.require(ChannelRole.PRESSURE).values == pytest.approx((300.0, 290.0))
    assert role_result.require(ChannelRole.GAS_TEMPERATURE).values == pytest.approx((20.0, 0.0))
    assert role_result.require(ChannelRole.LIQUID_TEMPERATURE).values == pytest.approx((19.0, 18.0))
    assert legacy_result.series["Давление"] == pytest.approx((300.0, 290.0))
    assert legacy_result.series["ТемператураГаза"] == pytest.approx((20.0, 0.0))
    assert legacy_result.series["ТемператураЖидкости"] == pytest.approx((19.0, 18.0))
    for metadata in (role_result.metadata, legacy_result.metadata):
        assert metadata["duplicate_time_rows_merged"] == "3"
        assert metadata["duplicate_timestamp_groups_merged"] == "1"
        assert metadata["subnormal_sensor_values_ignored"] == "6"
        assert metadata["incomplete_timestamp_groups_dropped"] == "0"


def test_both_parsers_drop_incomplete_sentinel_timestamp_without_filling(
    tmp_path: Path,
) -> None:
    sentinel = 5.04467447156934e-44
    dataframe = pd.DataFrame(
        {
            "Время": [
                "2024-01-01 00:00:00",
                "2024-01-01 00:00:01",
                "2024-01-01 00:00:02",
            ],
            "Давление": [300.0, sentinel, 290.0],
            "ТемператураГаза": [20.0, 20.0, 19.0],
            "ТемператураЖидкости": [19.0, 19.0, 18.0],
        }
    )
    path = tmp_path / "sentinel-gap.csv"
    dataframe.to_csv(path, sep=";", index=False)

    role_result = _parse(path)
    legacy_result = LegacyExcelParser.parse_file(
        path,
        time_column="Время",
        data_columns=[
            {"column": "Давление", "unit": "0.1 бар", "required": True},
            {"column": "ТемператураГаза", "unit": "°C", "required": True},
            {"column": "ТемператураЖидкости", "unit": "°C", "required": True},
        ],
    )

    assert role_result.hours == pytest.approx((0.0, 2.0 / 3600.0))
    assert legacy_result.hours == pytest.approx((0.0, 2.0 / 3600.0))
    assert role_result.require(ChannelRole.PRESSURE).values == pytest.approx((300.0, 290.0))
    assert legacy_result.series["Давление"] == pytest.approx((300.0, 290.0))
    for metadata in (role_result.metadata, legacy_result.metadata):
        assert metadata["subnormal_sensor_values_ignored"] == "1"
        assert metadata["incomplete_timestamp_groups_dropped"] == "1"


def test_parser_does_not_hide_bad_numeric_in_later_duplicate(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe.loc[1, "Время"] = dataframe.loc[0, "Время"]
    dataframe["Давление"] = dataframe["Давление"].astype(object)
    dataframe.loc[1, "Давление"] = "abc"
    dataframe.to_csv(path, sep=";", index=False)

    with pytest.raises(ExcelParseError, match="Давление.*строка 3.*abc"):
        _parse(path)


@pytest.mark.parametrize(
    ("timestamps", "expected"),
    [
        (("2024-01-02", "2024-01-03"), ("2024-01-02T00:00:00", "2024-01-03T00:00:00")),
        (("01/02/2024", "02/02/2024"), ("2024-02-01T00:00:00", "2024-02-02T00:00:00")),
        (
            ("2024-01-02T00:00:00Z", "2024-01-03T00:00:00Z"),
            ("2024-01-02T00:00:00+00:00", "2024-01-03T00:00:00+00:00"),
        ),
    ],
)
def test_parser_distinguishes_iso_and_day_first_dates(
    tmp_path: Path,
    timestamps: tuple[str, str],
    expected: tuple[str, str],
) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Время"] = list(timestamps)
    dataframe.to_csv(path, sep=";", index=False)

    assert _parse(path).timestamps_iso == expected


@pytest.mark.parametrize(
    ("timestamps", "expected"),
    [
        ((45292, 45293), ("2024-01-01T00:00:00", "2024-01-02T00:00:00")),
        ((20240102, 20240103), ("2024-01-02T00:00:00", "2024-01-03T00:00:00")),
    ],
)
def test_parser_handles_explicit_numeric_date_formats(
    tmp_path: Path,
    timestamps: tuple[int, int],
    expected: tuple[str, str],
) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Время"] = list(timestamps)
    dataframe.to_csv(path, sep=";", index=False)

    assert _parse(path).timestamps_iso == expected


def test_parser_rejects_ambiguous_unix_numeric_timestamp(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Время"] = [1_704_067_200, 1_704_070_800]
    dataframe.to_csv(path, sep=";", index=False)

    with pytest.raises(ExcelParseError, match="Неоднозначный числовой timestamp"):
        _parse(path)


def test_parser_rejects_duplicate_role_mapping(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)

    with pytest.raises(ExcelParseError, match="сразу двум каналам"):
        _parse(
            path,
            column_overrides={ChannelRole.GAS_TEMPERATURE: "Давление"},
        )


def test_parser_rejects_time_column_used_as_channel(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)

    with pytest.raises(ExcelParseError, match="одновременно быть временем"):
        _parse(
            path,
            column_overrides={ChannelRole.PRESSURE: "Время"},
        )


def test_parser_normalizes_pressure_to_sensor_units(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Давление"] = dataframe["Давление"] / 10.0
    dataframe.to_csv(path, sep=";", index=False)

    dataset = _parse(
        path,
        unit_overrides={ChannelRole.PRESSURE: "бар"},
    )

    pressure = dataset.require(ChannelRole.PRESSURE)
    assert pressure.unit == "0.1 бар"
    assert pressure.values == pytest.approx((300.0, 250.0))


@pytest.mark.parametrize(
    ("source_unit", "source_value"),
    [
        ("0.1 бар", 10.0),
        ("бар", 1.0),
        ("кПа", 100.0),
        ("МПа", 0.1),
        ("Па", 100_000.0),
        ("атм", 100.0 / 101.325),
        ("psi", 100.0 / 6.894757293168),
        ("мм рт. ст.", 100.0 / 0.13332236842),
    ],
)
def test_parser_supports_every_pressure_unit(
    tmp_path: Path,
    source_unit: str,
    source_value: float,
) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Давление"] = source_value
    dataframe.to_csv(path, sep=";", index=False)

    pressure = _parse(
        path,
        unit_overrides={ChannelRole.PRESSURE: source_unit},
    ).require(ChannelRole.PRESSURE)

    assert pressure.unit == "0.1 бар"
    assert pressure.values == pytest.approx((10.0, 10.0))


def test_parser_rejects_unknown_pressure_unit(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)

    with pytest.raises(ExcelParseError, match="Неизвестная единица давления"):
        _parse(path, unit_overrides={ChannelRole.PRESSURE: "фунт/см²"})


@pytest.mark.parametrize(
    ("source_unit", "source_value"),
    [
        ("°C", 20.0),
        ("C", 20.0),
        ("С", 20.0),
        ("K", 293.15),
        ("К", 293.15),
        ("°F", 68.0),
    ],
)
def test_parser_normalizes_temperature_to_celsius(
    tmp_path: Path,
    source_unit: str,
    source_value: float,
) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["ТемператураГаза"] = source_value
    dataframe.to_csv(path, sep=";", index=False)

    temperature = _parse(
        path,
        unit_overrides={ChannelRole.GAS_TEMPERATURE: source_unit},
    ).require(ChannelRole.GAS_TEMPERATURE)

    assert temperature.unit == "°C"
    assert temperature.values == pytest.approx((20.0, 20.0))


def test_parser_rejects_temperature_at_or_below_absolute_zero(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["ТемператураГаза"] = 0.0
    dataframe.to_csv(path, sep=";", index=False)

    with pytest.raises(ExcelParseError, match="абсолютного нуля"):
        _parse(path, unit_overrides={ChannelRole.GAS_TEMPERATURE: "K"})


def test_parser_rejects_resource_limit_before_full_analysis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_autoclave_csv(tmp_path)
    monkeypatch.setattr(excel_parser_module, "_MAX_DATA_ROWS", 1)

    with pytest.raises(ExcelParseError, match="больше 1 строк"):
        _parse(path)


def _post_analyze(
    client: TestClient,
    file_path: Path,
    request: dict[str, object],
):
    with file_path.open("rb") as handle:
        return client.post(
            "/api/installations/analyze",
            files={"file": (file_path.name, handle, "application/octet-stream")},
            data={"request": json.dumps(request, ensure_ascii=False)},
        )


def _transition_config(*, installation: str = "autoclave") -> dict[str, object]:
    return {
        "installation": installation,
        "gas": "co2",
        "electrolyte": "none",
        "method": "gas_liquid_transition",
        "reactor_volume_m3": 1.0e-3,
        "stoichiometric_number": 6.0,
        "m_s_g": 100.0,
        "m_g_g": 10.0,
    }


def test_unit_override_survives_transition_reparse(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["Давление"] = dataframe["Давление"] / 10.0
    dataframe.to_csv(path, sep=";", index=False)

    with TestClient(app) as client:
        analyzed = _post_analyze(
            client,
            path,
            {"installation": "autoclave", "unit_overrides": {"pressure": "бар"}},
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        pressure_chart = next(chart for chart in payload["charts"] if chart["role"] == "pressure")
        assert pressure_chart["traces"][0]["y"] == pytest.approx([30.0, 25.0])

        transitioned = client.post(
            "/api/transition",
            json={
                "file_token": payload["file_token"],
                "config": _transition_config(),
                "marker_initial": {"timestamp_iso": payload["timestamps_iso"][0]},
                "marker_final": {"timestamp_iso": payload["timestamps_iso"][-1]},
            },
        )

    assert transitioned.status_code == 200, transitioned.text
    assert transitioned.json()["P_ini_Pa"] == pytest.approx(3_000_000.0)


def test_kelvin_override_survives_analyze_to_transition(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    dataframe = pd.read_csv(path, sep=";")
    dataframe["ТемператураГаза"] = dataframe["ТемператураГаза"] + 273.15
    dataframe.to_csv(path, sep=";", index=False)

    with TestClient(app) as client:
        analyzed = _post_analyze(
            client,
            path,
            {
                "installation": "autoclave",
                "unit_overrides": {"gas_temperature": "K"},
            },
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        temperature_chart = next(
            chart for chart in payload["charts"] if chart["role"] == "gas_temperature"
        )
        assert temperature_chart["traces"][0]["y"] == pytest.approx([20.0, 10.0])
        assert temperature_chart["layout"]["yaxis"]["title"].endswith("(°C)")

        transitioned = client.post(
            "/api/transition",
            json={
                "file_token": payload["file_token"],
                "config": _transition_config(),
                "marker_initial": {"timestamp_iso": payload["timestamps_iso"][0]},
                "marker_final": {"timestamp_iso": payload["timestamps_iso"][-1]},
            },
        )

    assert transitioned.status_code == 200, transitioned.text
    assert transitioned.json()["T_ini_K"] == pytest.approx(293.15)


@pytest.mark.parametrize(
    "unit_overrides",
    [
        {"pressure": "неизвестная"},
        {"gas_temperature": "rankine"},
        {"not_a_channel": "бар"},
    ],
)
def test_analyze_rejects_invalid_unit_overrides(
    tmp_path: Path,
    unit_overrides: dict[str, str],
) -> None:
    path = _write_autoclave_csv(tmp_path)

    with TestClient(app) as client:
        response = _post_analyze(
            client,
            path,
            {"installation": "autoclave", "unit_overrides": unit_overrides},
        )

    assert response.status_code == 400


def test_transition_rejects_token_for_another_installation(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    with TestClient(app) as client:
        analyzed = _post_analyze(client, path, {"installation": "autoclave"}).json()
        response = client.post(
            "/api/transition",
            json={
                "file_token": analyzed["file_token"],
                "config": _transition_config(installation="small_setup"),
                "marker_initial": {"timestamp_iso": analyzed["timestamps_iso"][0]},
                "marker_final": {"timestamp_iso": analyzed["timestamps_iso"][-1]},
            },
        )

    assert response.status_code == 400
    assert "проанализирован для установки" in response.json()["detail"]


def test_transition_rejects_non_exact_timestamp(tmp_path: Path) -> None:
    path = _write_autoclave_csv(tmp_path)
    with TestClient(app) as client:
        analyzed = _post_analyze(client, path, {"installation": "autoclave"}).json()
        response = client.post(
            "/api/transition",
            json={
                "file_token": analyzed["file_token"],
                "config": _transition_config(),
                "marker_initial": {"timestamp_iso": analyzed["timestamps_iso"][0]},
                "marker_final": {"timestamp_iso": "2099-01-01T00:00:00"},
            },
        )

    assert response.status_code == 400
    assert "отсутствует" in response.json()["detail"]


def test_cube_analysis_is_rejected_as_in_development(tmp_path: Path) -> None:
    path = tmp_path / "cube.csv"
    path.write_text(
        "Время;X\n2024-01-01 00:00:00;1\n",
        encoding="utf-8",
    )
    with TestClient(app) as client:
        response = _post_analyze(client, path, {"installation": "cube"})

    assert response.status_code == 400
    assert "разработке" in response.json()["detail"]


def test_installation_analyze_rejects_empty_and_unsupported_uploads() -> None:
    request = json.dumps({"installation": "autoclave"})
    with TestClient(app) as client:
        empty = client.post(
            "/api/installations/analyze",
            files={"file": ("empty.csv", b"", "text/csv")},
            data={"request": request},
        )
        unsupported = client.post(
            "/api/installations/analyze",
            files={"file": ("dataset.exe", b"not a table", "application/octet-stream")},
            data={"request": request},
        )

    assert empty.status_code == 400
    assert "пуст" in empty.json()["detail"].lower()
    assert unsupported.status_code == 400
    assert "неподдерживаемый" in unsupported.json()["detail"].lower()


def test_installation_analyze_maps_upload_limit_to_413(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_oversized_upload(*_args: object, **_kwargs: object) -> bytes:
        raise UploadTooLargeError("Файл слишком большой: тестовый лимит")

    monkeypatch.setattr(analyze_api, "read_upload_limited", reject_oversized_upload)
    with TestClient(app) as client:
        response = client.post(
            "/api/installations/analyze",
            files={"file": ("dataset.csv", b"data", "text/csv")},
            data={"request": json.dumps({"installation": "autoclave"})},
        )

    assert response.status_code == 413
    assert "слишком большой" in response.json()["detail"].lower()


def test_installation_analyze_hides_internal_error_and_cleans_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_autoclave_csv(tmp_path)
    cache_dir = tmp_path / "cache"
    cache = FileCache(storage_dir=cache_dir)

    class ExplodingAnalysisService:
        @staticmethod
        def analyze(**_kwargs: object) -> None:
            raise RuntimeError("internal-secret")

    monkeypatch.setattr(analyze_api, "get_file_cache", lambda: cache)
    monkeypatch.setattr(
        analyze_api,
        "get_analysis_service",
        lambda: ExplodingAnalysisService(),
    )
    with TestClient(app) as client:
        response = _post_analyze(client, path, {"installation": "autoclave"})

    assert response.status_code == 500
    assert response.json()["detail"] == "Внутренняя ошибка анализа"
    assert "internal-secret" not in response.text
    assert not list(cache_dir.iterdir())


def test_transition_hides_unexpected_internal_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = FileCache(storage_dir=tmp_path / "cache")
    token = cache.put(b"content", original_name="dataset.csv", installation_key="autoclave")

    class ExplodingTransitionService:
        @staticmethod
        def compute(**_kwargs: object) -> None:
            raise RuntimeError("internal-secret")

    monkeypatch.setattr(transition_api, "get_file_cache", lambda: cache)
    monkeypatch.setattr(
        transition_api,
        "get_transition_service",
        lambda: ExplodingTransitionService(),
    )
    with TestClient(app) as client:
        response = client.post(
            "/api/transition",
            json={
                "file_token": token,
                "config": _transition_config(),
                "marker_initial": {"timestamp_iso": "2024-01-01T00:00:00"},
                "marker_final": {"timestamp_iso": "2024-01-01T01:00:00"},
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Внутренняя ошибка расчёта §7"
    assert "internal-secret" not in response.text
    assert cache.get(token).path.exists()


def test_transition_schema_and_domain_reject_nan() -> None:
    request = {
        "file_token": "token",
        "config": _transition_config() | {"m_s_g": math.nan},
        "marker_initial": {"timestamp_iso": "2024-01-01T00:00:00"},
        "marker_final": {"timestamp_iso": "2024-01-01T01:00:00"},
    }
    with pytest.raises(PydanticValidationError):
        TransitionRequest.model_validate(request)

    with pytest.raises(PydanticValidationError):
        TransitionRequest.model_validate(
            request
            | {
                "config": _transition_config(installation="   "),
            }
        )

    inputs = TransitionInputs(
        gas=resolve_gas("co2"),
        solution=PureWater(),
        reactor_volume_m3=1.0e-3,
        stoichiometric_number=6.0,
        m_s_g=math.nan,
        m_g_g=10.0,
        P_ini_sensor=300.0,
        T_ini_C=20.0,
        P_fin_sensor=250.0,
        T_fin_C=10.0,
    )
    with pytest.raises(DomainValidationError, match="NaN"):
        compute_transition(inputs)
