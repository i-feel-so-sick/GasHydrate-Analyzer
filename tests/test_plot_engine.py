import matplotlib
import numpy as np
import pytest

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from visualize_app.models import ExperimentalData
from visualize_app.models import PlotSettings
from visualize_app.services.plot_engine import PlotEngine
from visualize_app.services.solubility_engine import SolubilityResult
from visualize_app.services.solubility_plot_engine import create_pressure_plot


def test_failed_plot_creation_closes_partial_figure() -> None:
    existing_figures = set(plt.get_fignums())
    data = ExperimentalData(hours=[0.0, 1.0], series={"value": [1.0, 2.0]})
    settings = PlotSettings(show_markers=True, marker_style="invalid-marker")

    with pytest.raises(ValueError, match="marker"):
        PlotEngine().create_time_series_plot(data, ["value"], settings=settings)

    assert set(plt.get_fignums()) == existing_figures


def test_failed_solubility_plot_is_not_registered_globally() -> None:
    existing_figures = set(plt.get_fignums())
    empty = np.array([], dtype=float)
    result = SolubilityResult(
        time_hours=empty,
        pressure_bar=empty,
        temperature_c=empty,
        dissolved_mol=empty,
        max_dissolved_mol=empty,
        gas_mol=empty,
        total_mol=empty,
        saturation_pct=empty,
    )

    with pytest.raises(ValueError):
        create_pressure_plot(result)

    assert set(plt.get_fignums()) == existing_figures
