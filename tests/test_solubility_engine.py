import math

import numpy as np
import pytest

from visualize_app.models import ExperimentalData
from visualize_app.services.solubility_engine import analyze_solubility
from visualize_app.services.solubility_engine import detect_injection_events
from visualize_app.services.solubility_engine import liters_to_cubic_meters


def _data(
    pressures: list[float],
    temperatures: list[float],
    *,
    hours: list[float] | None = None,
    pressure_unit: str | None = "бар",
    temperature_unit: str = "°C",
) -> ExperimentalData:
    if hours is None:
        hours = [float(index) for index in range(len(pressures))]
    units = {"ТемператураЖидкости": temperature_unit}
    if pressure_unit is not None:
        units["Давление"] = pressure_unit
    return ExperimentalData(
        hours=hours,
        series={
            "Давление": pressures,
            "ТемператураЖидкости": temperatures,
        },
        units=units,
    )


def test_liters_are_converted_to_cubic_meters() -> None:
    assert liters_to_cubic_meters(0.15) == pytest.approx(0.00015)
    assert liters_to_cubic_meters(1.0) == pytest.approx(0.001)


def test_pressure_coefficient_is_applied_before_unit_conversion() -> None:
    result = analyze_solubility(
        _data([100.0], [20.0], pressure_unit="кПа"),
        pressure_coefficient=2.0,
    )

    assert result.pressure_bar.tolist() == pytest.approx([2.0])


@pytest.mark.parametrize("pressure_unit", [None, ""])
def test_missing_and_blank_pressure_units_use_same_default(pressure_unit: str | None) -> None:
    result = analyze_solubility(_data([100.0], [20.0], pressure_unit=pressure_unit))

    assert result.pressure_bar.tolist() == pytest.approx([10.0])


@pytest.mark.parametrize(
    ("value", "unit"),
    [
        (293.15, "K"),
        (68.0, "°F"),
    ],
)
def test_supported_temperature_units_are_converted_to_celsius(value: float, unit: str) -> None:
    result = analyze_solubility(_data([10.0], [value], temperature_unit=unit))

    assert result.temperature_c.tolist() == pytest.approx([20.0])


def test_nonfinite_and_nonphysical_rows_are_filtered() -> None:
    result = analyze_solubility(
        _data(
            [10.0, 10.0, math.inf, -1.0],
            [20.0, 20.0, 20.0, -300.0],
            hours=[0.0, math.nan, 2.0, 3.0],
        )
    )

    assert result.time_hours.tolist() == [0.0]
    assert result.pressure_bar.tolist() == [10.0]
    assert np.all(np.isfinite(result.gas_mol))
    assert np.all(np.isfinite(result.max_dissolved_mol))


@pytest.mark.parametrize(
    "data",
    [
        _data([0.0, -1.0], [20.0, 20.0]),
        _data([math.nan, math.inf], [20.0, 20.0]),
        _data([10.0, 10.0], [-273.15, -300.0]),
    ],
)
def test_all_invalid_rows_raise_clear_error(data: ExperimentalData) -> None:
    with pytest.raises(ValueError, match="Нет корректных точек"):
        analyze_solubility(data)


@pytest.mark.parametrize(
    ("V_total", "V_water", "m_water"),
    [
        (0.0, 0.0001, 0.1),
        (0.00015, 0.0, 0.1),
        (0.00015, 0.0001, 0.0),
        (0.0001, 0.0001, 0.1),
        (0.0001, 0.0002, 0.1),
        (math.nan, 0.0001, 0.1),
    ],
)
def test_invalid_volumes_and_mass_are_rejected(
    V_total: float, V_water: float, m_water: float
) -> None:
    with pytest.raises(ValueError):
        analyze_solubility(
            _data([10.0], [20.0]),
            V_total=V_total,
            V_water=V_water,
            m_water=m_water,
        )


@pytest.mark.parametrize("coefficient", [0.0, -1.0, math.nan, math.inf])
def test_invalid_pressure_coefficient_is_rejected(coefficient: float) -> None:
    with pytest.raises(ValueError, match="Коэффициент давления"):
        analyze_solubility(_data([10.0], [20.0]), pressure_coefficient=coefficient)


def test_unknown_units_are_rejected_instead_of_silently_rescaled() -> None:
    with pytest.raises(ValueError, match="Неизвестная единица давления"):
        analyze_solubility(_data([10.0], [20.0], pressure_unit="mystery"))


def test_out_of_order_samples_are_sorted_before_calculation() -> None:
    result = analyze_solubility(
        _data([12.0, 10.0, 11.0], [22.0, 20.0, 21.0], hours=[2.0, 0.0, 1.0])
    )

    assert result.time_hours.tolist() == [0.0, 1.0, 2.0]
    assert result.pressure_bar.tolist() == [10.0, 11.0, 12.0]
    assert result.temperature_c.tolist() == [20.0, 21.0, 22.0]


def test_duplicate_measurement_times_are_rejected() -> None:
    with pytest.raises(ValueError, match="дубликаты"):
        analyze_solubility(_data([10.0, 11.0], [20.0, 21.0], hours=[0.0, 0.0]))


@pytest.mark.parametrize("value", [1.5, -1, math.nan, math.inf, True])
def test_injection_spacing_must_be_a_non_negative_integer(value) -> None:
    with pytest.raises(ValueError, match="интервал"):
        detect_injection_events(np.array([10.0, 11.0]), min_time_between_injections=value)
