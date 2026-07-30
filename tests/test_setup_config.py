import json
import math

from visualize_app.utils import setup_config as setup_config_module
from visualize_app.utils.setup_config import SetupConfig
from visualize_app.utils.setup_config import SetupConfigManager


def test_create_setup_preserves_pressure_coefficient(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(setup_config_module, "get_app_data_dir", lambda: tmp_path)
    manager = SetupConfigManager()

    created = manager.create_setup(
        name="Test setup",
        pressure_coefficient=2.5,
        vessel_volume=0.15,
        water_volume=0.1,
        time_column="Время",
        data_columns=[{"column": "Давление", "unit": "бар", "required": True}],
    )

    assert created.pressure_coefficient == 2.5
    assert "pressure_coefficient" not in created.parameters

    reloaded = SetupConfigManager().get_setup_by_id(created.id)
    assert reloaded is not None
    assert reloaded.pressure_coefficient == 2.5


def test_load_migrates_legacy_misplaced_pressure_coefficient(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(setup_config_module, "get_app_data_dir", lambda: tmp_path)
    (tmp_path / "setups.json").write_text(
        json.dumps(
            {
                "setups": [
                    {
                        "id": "legacy",
                        "name": "Legacy setup",
                        "pressure_coefficient": 1.0,
                        "vessel_volume": 0.15,
                        "water_volume": 0.1,
                        "parameters": {"pressure_coefficient": 3.0, "keep": "value"},
                        "time_column": "Время",
                        "data_columns": [{"column": "Давление", "unit": "бар", "required": True}],
                    }
                ],
                "current_setup_id": "legacy",
            }
        ),
        encoding="utf-8",
    )

    setup = SetupConfigManager().get_current_setup()

    assert setup is not None
    assert setup.pressure_coefficient == 3.0
    assert setup.parameters == {"keep": "value"}


def test_setup_requires_a_finite_nonempty_gas_phase() -> None:
    assert SetupConfig(name="Valid", vessel_volume=0.15, water_volume=0.1).is_configured()
    assert not SetupConfig(name="Full", vessel_volume=0.1, water_volume=0.1).is_configured()
    assert not SetupConfig(name="NaN", vessel_volume=math.nan, water_volume=0.1).is_configured()
