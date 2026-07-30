from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from visualize_app.core import AppState
from visualize_app.models import ExperimentalData


def test_loading_new_data_resets_stale_time_filter() -> None:
    old_figure = plt.figure()
    state = AppState(
        time_filter=(100.0, 200.0),
        signal_downsample_factor=50,
        figures={"old": old_figure},
        plot_order=["old"],
        current_plot="old",
        sol_plot_order=["old-solubility"],
        current_sol_plot="old-solubility",
    )
    data = ExperimentalData(hours=[0.0, 1.0], series={"value": [1.0, 2.0]})

    state.load_data(data, Path("new.xlsx"))

    assert state.time_filter is None
    assert state.signal_downsample_factor == 1
    assert state.figures == {}
    assert state.plot_order == []
    assert state.current_plot == ""
    assert state.sol_plot_order == []
    assert state.current_sol_plot == ""
    assert not plt.fignum_exists(old_figure.number)


def test_clear_data_closes_owned_figures() -> None:
    data_figure = plt.figure()
    solubility_figure = plt.figure()
    state = AppState(
        figures={"data": data_figure},
        solubility_figures={"solubility": solubility_figure},
    )

    state.clear_data()

    assert not plt.fignum_exists(data_figure.number)
    assert not plt.fignum_exists(solubility_figure.number)
    assert state.figures == {}
    assert state.solubility_figures == {}
