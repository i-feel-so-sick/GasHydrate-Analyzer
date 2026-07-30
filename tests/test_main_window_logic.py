from types import SimpleNamespace

import numpy as np
from matplotlib.figure import Figure

import visualize_app.ui.main_window as main_window_module
from visualize_app.core import AppState
from visualize_app.core import EventBus
from visualize_app.models import ExperimentalData
from visualize_app.ui.main_window import MainWindow
from visualize_app.utils.setup_config import SetupConfig


def test_solubility_path_converts_setup_liters_and_passes_coefficient(monkeypatch) -> None:
    data = ExperimentalData(
        hours=[0.0],
        series={"Давление": [10.0], "ТемператураЖидкости": [20.0]},
        units={"Давление": "бар", "ТемператураЖидкости": "°C"},
    )
    setup = SetupConfig(
        name="Lab setup",
        vessel_volume=0.15,
        water_volume=0.1,
        pressure_coefficient=2.5,
    )
    captured: dict[str, float] = {}

    def fake_analysis(_data, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(time_hours=np.array([0.0]), injection_indices=[])

    monkeypatch.setattr(main_window_module, "analyze_solubility", fake_analysis)
    monkeypatch.setattr(main_window_module, "create_pressure_plot", lambda *_args: Figure())
    monkeypatch.setattr(main_window_module, "create_accumulation_plot", lambda *_args: Figure())
    monkeypatch.setattr(main_window_module, "create_saturation_plot", lambda *_args: Figure())

    window = object.__new__(MainWindow)
    window.app_state = AppState(current_data=data)
    window.event_bus = EventBus()
    window.setup_config_manager = SimpleNamespace(get_current_setup=lambda: setup)

    window._generate_solubility_plots()

    assert captured["V_total"] == 0.00015
    assert captured["V_water"] == 0.0001
    assert captured["m_water"] == 0.1
    assert captured["pressure_coefficient"] == 2.5
    assert set(window.app_state.solubility_figures) == {
        "pressure",
        "accumulation",
        "saturation",
    }
