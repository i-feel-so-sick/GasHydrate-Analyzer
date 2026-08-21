"""Physically consistent CO2 inventory and solubility analysis.

The measured pressure/temperature history does not uniquely identify the
injected mass when CO2 can move between gas, liquid and hydrate phases.  This
module therefore reports an explicitly assumption-dependent inventory estimate:
at a detected short pressure jump the feed estimate is the observed increase of
the gas inventory.  Dissolution during the jump is deliberately not invented;
desorption, venting and a smooth feed cannot be separated from pressure and
temperature alone.

Gas density and fugacity are calculated with the Peng--Robinson equation of
state.  The equilibrium capacity of pure water is calculated from the
temperature-dependent Henry correlation with the Krichevsky--Kasarnovsky
fugacity and Poynting corrections.  Any non-gas inventory above that capacity
is retained as an explicit unresolved phase so the mass balance always remains
auditable; it is not silently labelled as hydrate.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from dataclasses import field
from typing import List

import numpy as np
from scipy.optimize import fsolve

from app.domain.legacy_data import ExperimentalData
from app.domain.pressure_units import convert_pressure_value
from app.domain.pressure_units import normalize_pressure_unit

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Физические константы (взяты напрямую из блокнота)
# ---------------------------------------------------------------------------

R = 8.314462618  # Дж/(моль·К)

# Параметры корреляции константы Генри: ln H = A + B/T + C*ln(T)
A = -144.44443
B = 8071.06186
C = 19.20040

# Критические параметры CO2
T_c_CO2 = 304.1282  # К
P_c_CO2 = 7.3773e6  # Па
T_TRIPLE_CO2 = 216.592  # К
CO2_ACENTRIC_FACTOR = 0.22394

# Span--Wagner ancillary for the CO2 liquid-vapour saturation line:
# ln(Psat/Pc) = Tc/T * sum(a_i * tau**t_i), tau = 1 - T/Tc.
CO2_VAPOR_PRESSURE_TERMS = (
    (-7.0602087, 1.0),
    (1.9391218, 1.5),
    (-1.6463597, 2.0),
    (-3.2995634, 4.0),
)

# Peng--Robinson parameters for pure CO2.
PR_OMEGA_A = 0.45724
PR_OMEGA_B = 0.07780
PR_KAPPA = 0.37464 + 1.54226 * CO2_ACENTRIC_FACTOR - 0.26992 * CO2_ACENTRIC_FACTOR**2

# Infinite-dilution partial molar volume of CO2 in water.  The 34.2 cm3/mol
# value is the ambient-condition recommendation used with the
# Krichevsky--Kasarnovsky correction (Harvey et al.; NIST implementation).
CO2_PARTIAL_MOLAR_VOLUME_M3_PER_MOL = 34.2e-6

# The selected Henry correlation and liquid-water standard state are validated
# at and above the freezing point.  Values below it are a documented smooth
# extrapolation because hydrate experiments can contain supercooled water.
SOLUBILITY_MODEL_MIN_T_C = 0.0

# Параметры уравнения Бертло
a_CO2 = 27 * R**2 * T_c_CO2**3 / (64 * P_c_CO2)
b_CO2 = R * T_c_CO2 / (8 * P_c_CO2)

# Параметры установки по умолчанию (как в блокноте)
V_TOTAL_DEFAULT = 0.00015  # м³ (150 мл)
V_WATER_DEFAULT = 0.0001  # м³ (100 мл)
M_WATER_DEFAULT = 0.1  # кг (100 г)


def _finite_float(value: float, name: str) -> float:
    """Return *value* as a finite float or raise a user-facing error."""
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} должно быть числом") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} должно быть конечным числом")
    return result


def liters_to_cubic_meters(value_liters: float) -> float:
    """Convert a finite volume in litres to cubic metres."""
    return _finite_float(value_liters, "Объём") / 1000.0


def _non_negative_int(value: int, name: str) -> int:
    """Return a finite, non-negative integer parameter."""
    if isinstance(value, bool):
        raise ValueError(f"{name} должно быть целым числом")
    numeric = _finite_float(value, name)
    if not numeric.is_integer() or numeric < 0:
        raise ValueError(f"{name} должно быть целым числом не меньше 0")
    return int(numeric)


# ---------------------------------------------------------------------------
# Контейнер результатов
# ---------------------------------------------------------------------------


@dataclass
class SolubilityResult:
    """Результаты анализа растворимости CO2."""

    time_hours: np.ndarray
    pressure_bar: np.ndarray
    temperature_c: np.ndarray
    dissolved_mol: np.ndarray
    max_dissolved_mol: np.ndarray
    gas_mol: np.ndarray
    total_mol: np.ndarray
    saturation_pct: np.ndarray
    injection_indices: List[int] = field(default_factory=list)
    gas_temperature_c: np.ndarray = field(default_factory=lambda: np.asarray([], dtype=float))
    injected_mol: np.ndarray = field(default_factory=lambda: np.asarray([], dtype=float))
    unresolved_mol: np.ndarray = field(default_factory=lambda: np.asarray([], dtype=float))
    mass_balance_residual_mol: np.ndarray = field(
        default_factory=lambda: np.asarray([], dtype=float)
    )
    model_warnings: list[str] = field(default_factory=list)

    @property
    def liquid_temperature_c(self) -> np.ndarray:
        """Temperature used for the aqueous equilibrium model."""
        return self.temperature_c

    @property
    def aqueous_upper_bound_mol(self) -> np.ndarray:
        """Non-gas CO2 allocated to water before any unresolved excess."""
        return self.dissolved_mol

    @property
    def cumulative_injected_mol(self) -> np.ndarray:
        """Cumulative observed gas-inventory increases at detected feeds."""
        return np.cumsum(self.injected_mol)


# ---------------------------------------------------------------------------
# Thermodynamic models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PengRobinsonState:
    """Gas-root state of the pure-CO2 Peng--Robinson equation."""

    compressibility_factor: float
    fugacity_coefficient: float
    gas_root_is_stable: bool
    stable_fugacity_coefficient: float


def co2_saturation_pressure_bar(T_celsius: float) -> float:
    """CO2 liquid-vapour saturation pressure from the Span--Wagner ancillary."""
    T_celsius = _finite_float(T_celsius, "Температура")
    temperature_k = T_celsius + 273.15
    if not T_TRIPLE_CO2 <= temperature_k <= T_c_CO2:
        raise ValueError(
            "Давление насыщения CO₂ определено только между тройной и критической точками"
        )
    tau = 1.0 - temperature_k / T_c_CO2
    exponent = (
        T_c_CO2
        / temperature_k
        * sum(coefficient * tau**power for coefficient, power in CO2_VAPOR_PRESSURE_TERMS)
    )
    pressure_bar = P_c_CO2 / 1e5 * math.exp(exponent)
    if not math.isfinite(pressure_bar) or pressure_bar <= 0.0:
        raise ValueError("Давление насыщения CO₂ получилось некорректным")
    return pressure_bar


def _peng_robinson_ln_phi(z: float, reduced_a: float, reduced_b: float) -> float:
    """Return ``ln(phi)`` for one physically admissible PR root."""
    if reduced_b <= 1e-14:
        return 0.0
    if z <= reduced_b:
        raise ValueError("Некорректный корень уравнения Пенга—Робинсона")

    sqrt_two = math.sqrt(2.0)
    numerator = z + (1.0 + sqrt_two) * reduced_b
    denominator = z + (1.0 - sqrt_two) * reduced_b
    if numerator <= 0.0 or denominator <= 0.0:
        raise ValueError("Не удалось рассчитать фугитивность CO₂")

    attraction = reduced_a / (2.0 * sqrt_two * reduced_b)
    return z - 1.0 - math.log(z - reduced_b) - attraction * math.log(numerator / denominator)


def peng_robinson_state(P_bar: float, T_celsius: float) -> PengRobinsonState:
    """Return gas-root compressibility and fugacity coefficient for CO2.

    The largest admissible real root represents the head-space gas.  When the
    cubic has several roots, their residual Gibbs energies (``RT ln(phi)``)
    are compared so callers can warn if the gas root is metastable relative to
    a condensed CO2 root.
    """
    P_bar = _finite_float(P_bar, "Давление")
    T_celsius = _finite_float(T_celsius, "Температура")
    if P_bar < 0.0:
        raise ValueError("Давление не может быть отрицательным")
    temperature_k = T_celsius + 273.15
    if temperature_k <= 0.0:
        raise ValueError("Температура должна быть выше абсолютного нуля")
    if P_bar == 0.0:
        return PengRobinsonState(1.0, 1.0, True, 1.0)

    pressure_pa = P_bar * 1e5
    alpha = (1.0 + PR_KAPPA * (1.0 - math.sqrt(temperature_k / T_c_CO2))) ** 2
    attraction_parameter = PR_OMEGA_A * R**2 * T_c_CO2**2 / P_c_CO2 * alpha
    covolume_parameter = PR_OMEGA_B * R * T_c_CO2 / P_c_CO2
    reduced_a = attraction_parameter * pressure_pa / (R**2 * temperature_k**2)
    reduced_b = covolume_parameter * pressure_pa / (R * temperature_k)

    coefficients = np.asarray(
        [
            1.0,
            -(1.0 - reduced_b),
            reduced_a - 3.0 * reduced_b**2 - 2.0 * reduced_b,
            -(reduced_a * reduced_b - reduced_b**2 - reduced_b**3),
        ],
        dtype=float,
    )
    roots = np.roots(coefficients)
    admissible: list[tuple[float, float]] = []
    for root in roots:
        real = float(root.real)
        imag = float(root.imag)
        if abs(imag) > 1e-8 * max(1.0, abs(real)) or real <= reduced_b:
            continue
        try:
            ln_phi = _peng_robinson_ln_phi(real, reduced_a, reduced_b)
        except ValueError:
            continue
        if math.isfinite(ln_phi):
            admissible.append((real, ln_phi))

    if not admissible:
        raise ValueError("Уравнение Пенга—Робинсона не имеет физического корня")

    gas_z, gas_ln_phi = max(admissible, key=lambda item: item[0])
    stable_ln_phi = min(ln_phi for _z, ln_phi in admissible)
    gas_root_is_stable = gas_ln_phi <= stable_ln_phi + 1e-8
    if T_TRIPLE_CO2 < temperature_k < T_c_CO2:
        saturation_pressure_bar = co2_saturation_pressure_bar(T_celsius)
        if P_bar > saturation_pressure_bar * (1.0 + 1e-6):
            gas_root_is_stable = False
    fugacity_coefficient = math.exp(gas_ln_phi)
    stable_fugacity_coefficient = math.exp(stable_ln_phi)
    if not math.isfinite(fugacity_coefficient) or fugacity_coefficient <= 0.0:
        raise ValueError("Коэффициент фугитивности CO₂ получился некорректным")
    if not math.isfinite(stable_fugacity_coefficient) or stable_fugacity_coefficient <= 0.0:
        raise ValueError("Фугитивность устойчивой фазы CO₂ получилась некорректной")

    return PengRobinsonState(
        gas_z,
        fugacity_coefficient,
        gas_root_is_stable,
        stable_fugacity_coefficient,
    )


def n_from_peng_robinson(P_bar: float, T_celsius: float, V_gas: float) -> float:
    """Moles of head-space CO2 from ``PV = ZnRT`` with the PR gas root."""
    V_gas = _finite_float(V_gas, "Объём газа")
    if V_gas <= 0.0:
        raise ValueError("Объём газовой фазы должен быть больше 0")
    state = peng_robinson_state(P_bar, T_celsius)
    if P_bar == 0.0:
        return 0.0
    if not state.gas_root_is_stable:
        raise ValueError(
            "При заданных P и T устойчива конденсированная фаза CO₂; "
            "модель однородной газовой полости неприменима"
        )
    temperature_k = float(T_celsius) + 273.15
    moles = P_bar * 1e5 * V_gas / (state.compressibility_factor * R * temperature_k)
    if not math.isfinite(moles) or moles < 0.0:
        raise ValueError("Количество CO₂ в газовой фазе получилось некорректным")
    return moles


def n_from_berthelot(P_bar: float, T_celsius: float, V_gas: float) -> float:
    """Моли CO2 в газовой фазе по уравнению Бертло."""
    P_bar = _finite_float(P_bar, "Давление")
    T_celsius = _finite_float(T_celsius, "Температура")
    V_gas = _finite_float(V_gas, "Объём газа")
    if P_bar < 0:
        raise ValueError("Давление не может быть отрицательным")
    if V_gas <= 0:
        raise ValueError("Объём газовой фазы должен быть больше 0")

    P = P_bar * 1e5  # бар → Па
    T = T_celsius + 273.15  # °C → К
    if not math.isfinite(P) or not math.isfinite(T):
        raise ValueError("Промежуточные значения давления или температуры неконечны")
    if T <= 0:
        raise ValueError("Температура должна быть выше абсолютного нуля")
    if P == 0:
        return 0.0

    n0 = P * V_gas / (R * T)
    if not math.isfinite(n0) or n0 <= 0:
        raise ValueError("Не удалось получить конечное начальное приближение")

    def equation(n):
        n_value = float(np.asarray(n, dtype=float).reshape(-1)[0])
        if not math.isfinite(n_value) or n_value <= 0:
            return 1e10
        Vm = V_gas / n_value
        if Vm <= b_CO2:
            return 1e10
        P_calc = R * T / (Vm - b_CO2) - a_CO2 / (T * Vm**2)
        return P - P_calc

    try:
        sol, _info, ier, _msg = fsolve(equation, n0, full_output=True)
        candidate = float(sol[0])
        if ier != 1 or not math.isfinite(candidate) or candidate <= 0:
            return float(n0)
        if V_gas / candidate <= b_CO2:
            return float(n0)
        return candidate
    except (ArithmeticError, TypeError, ValueError):
        return float(n0)


def henry_const(t_C: float) -> float:
    """
    Константа Генри k_H(T) по трёхпараметрической формуле.
    Возвращает k_H в моль/(кг·бар).
    """
    t_C = _finite_float(t_C, "Температура")
    T = t_C + 273.15
    if T <= 0:
        raise ValueError("Температура должна быть выше абсолютного нуля")
    try:
        ln_H = A + B / T + C * math.log(T)
        H = math.exp(ln_H)  # моль/(м³·Па)
    except (OverflowError, ValueError) as exc:
        raise ValueError("Не удалось рассчитать константу Генри") from exc
    k_H = H * 1e5 / 1000  # моль/(кг·бар)
    if not math.isfinite(k_H) or k_H < 0:
        raise ValueError("Не удалось рассчитать константу Генри")
    return k_H


def water_vapor_pressure_bar(t_C: float) -> float:
    """Saturation vapor pressure of liquid water in bar.

    Above the triple point the IAPWS/Wagner expression is used.  Below it the
    Murphy--Koop expression for supercooled liquid water is used consistently
    with the aqueous (rather than ice) standard state of the solubility model.
    The correction is small at the multi-bar pressures analysed here, but it
    keeps CO2 partial pressure distinct from total pressure.
    """
    t_C = _finite_float(t_C, "Температура")
    temperature_k = t_C + 273.15
    if temperature_k <= 0.0:
        raise ValueError("Температура должна быть выше абсолютного нуля")

    if temperature_k < 273.16:
        ln_pressure_pa = (
            54.842763
            - 6763.22 / temperature_k
            - 4.210 * math.log(temperature_k)
            + 0.000367 * temperature_k
            + math.tanh(0.0415 * (temperature_k - 218.8))
            * (
                53.878
                - 1331.22 / temperature_k
                - 9.44523 * math.log(temperature_k)
                + 0.014025 * temperature_k
            )
        )
        pressure_pa = math.exp(ln_pressure_pa)
    else:
        critical_temperature = 647.096
        critical_pressure_pa = 22.064e6
        if temperature_k >= critical_temperature:
            raise ValueError("Температура воды должна быть ниже критической")
        tau = 1.0 - temperature_k / critical_temperature
        coefficients = (
            (-7.85951783, 1.0),
            (1.84408259, 1.5),
            (-11.7866497, 3.0),
            (22.6807411, 3.5),
            (-15.9618719, 4.0),
            (1.80122502, 7.5),
        )
        exponent = (
            critical_temperature
            / temperature_k
            * sum(coefficient * tau**power for coefficient, power in coefficients)
        )
        pressure_pa = critical_pressure_pa * math.exp(exponent)

    if not math.isfinite(pressure_pa) or pressure_pa < 0.0:
        raise ValueError("Давление насыщенного пара воды получилось некорректным")
    return pressure_pa / 1e5


def calculate_max_solubility(
    P_bar: float,
    T_celsius: float,
    m_water: float,
    *,
    gas_temperature_c: float | None = None,
) -> float:
    """Equilibrium dissolved CO2 capacity for pure water, in moles.

    The low-pressure Henry value is extended to elevated pressure using CO2
    fugacity from Peng--Robinson and the Krichevsky--Kasarnovsky Poynting
    correction.  This avoids treating a real 20--35 bar CO2 phase as an ideal
    gas and reproduces the established high-pressure water/CO2 data in the
    operating range much better than ``k_H * P``.  ``T_celsius`` is the liquid
    temperature used by Henry/KK; an independently measured gas temperature
    can be supplied for the gas-phase fugacity calculation.
    """
    P_bar = _finite_float(P_bar, "Давление")
    m_water = _finite_float(m_water, "Масса воды")
    if P_bar < 0:
        raise ValueError("Давление не может быть отрицательным")
    if m_water <= 0:
        raise ValueError("Масса воды должна быть больше 0")
    if P_bar == 0.0:
        return 0.0

    k_H = henry_const(T_celsius)
    temperature_k = float(T_celsius) + 273.15
    water_pressure_bar = water_vapor_pressure_bar(T_celsius)
    co2_partial_pressure_bar = max(0.0, P_bar - water_pressure_bar)
    if co2_partial_pressure_bar == 0.0:
        return 0.0

    fugacity_temperature_c = (
        T_celsius
        if gas_temperature_c is None
        else _finite_float(gas_temperature_c, "Температура газа")
    )
    state = peng_robinson_state(co2_partial_pressure_bar, fugacity_temperature_c)
    fugacity_bar = state.stable_fugacity_coefficient * co2_partial_pressure_bar
    pressure_increment_pa = max(0.0, P_bar - water_pressure_bar) * 1e5
    poynting_factor = math.exp(
        -CO2_PARTIAL_MOLAR_VOLUME_M3_PER_MOL * pressure_increment_pa / (R * temperature_k)
    )
    C_max = k_H * fugacity_bar * poynting_factor  # моль/кг
    n_max = C_max * m_water  # моль
    if not math.isfinite(n_max) or n_max < 0.0:
        raise ValueError("Максимальная растворимость получилась неконечной")
    return n_max


def calculate_gas_phase_moles(P_bar: float, T_celsius: float, V_gas: float) -> float:
    """Moles of CO2 in the gas phase (Peng--Robinson equation)."""
    return n_from_peng_robinson(P_bar, T_celsius, V_gas)


def detect_injection_events(
    pressures: np.ndarray,
    threshold: float = 0.5,
    min_time_between_injections: int = 1000,
    min_pressure_threshold: float = 10.0,
    *,
    time_hours: np.ndarray | None = None,
    min_time_between_injections_hours: float = 2.0,
) -> List[int]:
    """
    Определяет индексы подкачки газа по резким скачкам давления.

    Args:
        pressures: массив давления в барах
        threshold: минимальный скачок давления (бар) для детектирования подкачки
        min_time_between_injections: legacy spacing in samples when ``time_hours``
            is not supplied
        min_pressure_threshold: минимальное давление (бар), ниже которого скачки игнорируются
        time_hours: physical time axis.  When supplied, close pressure steps are
            grouped into one injection independently of the sampling frequency
        min_time_between_injections_hours: grouping interval on the physical
            time axis; the default treats pressure steps within one two-hour
            operating window as one feed operation
    """
    pressures = np.asarray(pressures, dtype=float)
    if pressures.ndim != 1:
        raise ValueError("Давление должно быть одномерным массивом")
    if not np.all(np.isfinite(pressures)):
        raise ValueError("Давление содержит NaN или Inf")
    threshold = _finite_float(threshold, "Порог подкачки")
    min_pressure_threshold = _finite_float(min_pressure_threshold, "Минимальное давление")
    min_time_between_injections = _non_negative_int(
        min_time_between_injections, "Минимальный интервал между подкачками"
    )
    if threshold < 0 or min_pressure_threshold < 0:
        raise ValueError("Пороги детектора подкачек не могут быть отрицательными")
    windows = _detect_injection_windows(
        pressures,
        threshold=threshold,
        min_time_between_injections=min_time_between_injections,
        min_pressure_threshold=min_pressure_threshold,
        time_hours=time_hours,
        min_time_between_injections_hours=min_time_between_injections_hours,
    )
    return [start for start, _end in windows]


def _detect_injection_windows(
    pressures: np.ndarray,
    *,
    threshold: float,
    min_time_between_injections: int,
    min_pressure_threshold: float,
    time_hours: np.ndarray | None,
    min_time_between_injections_hours: float,
) -> list[tuple[int, int]]:
    """Return inclusive candidate windows for distinct pressure injections."""
    candidates = [
        index
        for index in range(1, len(pressures))
        if pressures[index] - pressures[index - 1] > threshold
        and pressures[index] >= min_pressure_threshold
    ]
    if not candidates:
        return []

    if time_hours is None:
        windows: list[tuple[int, int]] = []
        last_injection_idx = -min_time_between_injections - 1
        for index in candidates:
            if index - last_injection_idx > min_time_between_injections:
                windows.append((index, index))
                last_injection_idx = index
        return windows

    time_values = np.asarray(time_hours, dtype=float)
    if time_values.ndim != 1 or len(time_values) != len(pressures):
        raise ValueError("Время и давление должны быть одномерными массивами одной длины")
    if not np.all(np.isfinite(time_values)):
        raise ValueError("Время содержит NaN или Inf")
    if len(time_values) > 1 and bool(np.any(np.diff(time_values) <= 0.0)):
        raise ValueError("Время должно строго возрастать")
    spacing_hours = _finite_float(
        min_time_between_injections_hours,
        "Минимальный интервал между подкачками во времени",
    )
    if spacing_hours < 0.0:
        raise ValueError("Минимальный интервал между подкачками не может быть отрицательным")

    grouped: list[list[int]] = [[candidates[0], candidates[0]]]
    for index in candidates[1:]:
        previous_candidate = grouped[-1][1]
        if time_values[index] - time_values[previous_candidate] <= spacing_hours:
            grouped[-1][1] = index
        else:
            grouped.append([index, index])
    return [(start, end) for start, end in grouped]


# ---------------------------------------------------------------------------
# Преобразование единиц давления
# ---------------------------------------------------------------------------


def _to_bar(values: np.ndarray, unit: str) -> np.ndarray:
    """Конвертация массива давления в бары."""
    source_unit = str(unit).strip() or "0.1 бар"
    normalized = normalize_pressure_unit(source_unit)
    if not normalized:
        raise ValueError(f"Неизвестная единица давления: {source_unit}")
    factor = convert_pressure_value(1.0, normalized, "бар")
    return np.asarray(values, dtype=float) * factor


def _to_celsius(values: np.ndarray, unit: str) -> np.ndarray:
    """Convert supported temperature units to degrees Celsius."""
    source_unit = str(unit).strip().casefold().replace("℃", "°c").replace("℉", "°f")
    compact_unit = "".join(
        character for character in source_unit if character.isalnum() or character == "°"
    )
    values = np.asarray(values, dtype=float)
    if compact_unit in {
        "",
        "°c",
        "°с",
        "c",
        "с",
        "degc",
        "градc",
        "градс",
        "градусc",
        "градусс",
        "celsius",
        "цельсий",
        "цельсия",
    }:
        return values
    if compact_unit in {"k", "°k", "к", "°к", "kelvin", "кельвин"}:
        return values - 273.15
    if compact_unit in {
        "°f",
        "°ф",
        "f",
        "ф",
        "degf",
        "градf",
        "градф",
        "градусf",
        "градусф",
        "fahrenheit",
        "фаренгейт",
    }:
        return (values - 32.0) * (5.0 / 9.0)
    raise ValueError(f"Неизвестная единица температуры: {unit}")


# ---------------------------------------------------------------------------
# Главная функция анализа
# ---------------------------------------------------------------------------


def analyze_solubility(
    data: ExperimentalData,
    injection_threshold: float = 0.5,
    min_time_between_injections: int = 1000,
    min_time_between_injections_hours: float = 2.0,
    min_pressure_threshold: float = 0.0,
    V_total: float = V_TOTAL_DEFAULT,
    V_water: float = V_WATER_DEFAULT,
    m_water: float = M_WATER_DEFAULT,
    pressure_coefficient: float = 1.0,
) -> SolubilityResult:
    """
    Полный расчёт растворимости CO2 из экспериментальных данных.

    Physical interpretation:
    - давление конвертируется в бары по единицам из data.units
    - аномальные точки с P ≤ 0 фильтруются перед расчётом
    - gas temperature is used for the PVT inventory and liquid temperature for
      the aqueous equilibrium
    - a detected short injection adds only the observed gas-inventory increase
    - the result preserves an explicit gas/dissolved/unresolved mass balance

    Args:
        min_pressure_threshold: минимальное давление (бар) для детектирования подкачек.
            0.0 = автоматически (30% от медианного давления).
    """
    V_total = _finite_float(V_total, "Общий объём")
    V_water = _finite_float(V_water, "Объём воды")
    m_water = _finite_float(m_water, "Масса воды")
    pressure_coefficient = _finite_float(pressure_coefficient, "Коэффициент давления")
    min_time_between_injections_hours = _finite_float(
        min_time_between_injections_hours,
        "Минимальный интервал между подкачками во времени",
    )
    if V_total <= 0 or V_water <= 0 or m_water <= 0:
        raise ValueError("Объёмы и масса воды должны быть больше 0")
    if V_water >= V_total:
        raise ValueError("Объём воды должен быть меньше общего объёма")
    if pressure_coefficient <= 0:
        raise ValueError("Коэффициент давления должен быть больше 0")
    if min_time_between_injections_hours < 0.0:
        raise ValueError("Минимальный интервал между подкачками не может быть отрицательным")

    model_warnings = [
        "Количество поданного CO₂ оценено по наблюдаемому приросту газовой фазы. "
        "Это не измерение полного потока: для точного накопления нужны расходомер "
        "или масса поданного CO₂.",
        "Между детектированными подачами сосуд считается закрытым; утечку, "
        "сброс или плавную подачу по одним P и T определить нельзя.",
        "Негазовая часть до расчётного предела отнесена к раствору как верхняя "
        "оценка; по одним P и T отделить растворённый CO₂ от гидрата невозможно.",
        "Равновесный предел рассчитан для чистой воды и чистого CO₂; соли, "
        "промоутеры и газовые примеси изменяют растворимость.",
    ]

    # Resolve scientific channels deterministically.  Silently taking the
    # last matching signal makes the result depend on column order when a file
    # contains several pressure sensors or several liquid probes.
    pressure_col = _resolve_measurement_column(
        data,
        label="давления",
        exact_names={"давление", "pressure"},
        name_token_groups=(("давлен",), ("pressure",)),
    )
    liquid_col = _resolve_measurement_column(
        data,
        label="температуры жидкости",
        exact_names={
            "температуражидкости",
            "liquidtemperature",
            "температураводы",
            "watertemperature",
        },
        name_token_groups=(
            ("температур", "жидк"),
            ("температур", "вод"),
            ("temperature", "liquid"),
            ("temp", "liquid"),
            ("temperature", "water"),
            ("temp", "water"),
        ),
    )
    gas_col = _resolve_measurement_column(
        data,
        label="температуры газа",
        exact_names={
            "температурагаза",
            "gastemperature",
        },
        name_token_groups=(
            ("температур", "газ"),
            ("temperature", "gas"),
            ("temp", "gas"),
        ),
        required=False,
    )

    try:
        time_hours = np.asarray(data.hours, dtype=float)
        raw_pressure = np.asarray(data.series[pressure_col], dtype=float)
        raw_liquid_temperature = np.asarray(data.series[liquid_col], dtype=float)
        if gas_col is None:
            raw_gas_temperature = raw_liquid_temperature.copy()
            model_warnings.append(
                "Канал температуры газа отсутствует; для PVT-расчёта использована "
                "температура жидкости."
            )
        else:
            raw_gas_temperature = np.asarray(data.series[gas_col], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("Давление, температура и время должны быть числами") from exc

    if any(
        array.ndim != 1
        for array in (
            time_hours,
            raw_pressure,
            raw_liquid_temperature,
            raw_gas_temperature,
        )
    ):
        raise ValueError("Данные для расчёта растворимости должны быть одномерными")
    if len(time_hours) == 0:
        raise ValueError("Нет данных для расчёта растворимости")

    # Конвертация давления в бары
    pressure_unit = data.units.get(pressure_col, "") or "0.1 бар"
    pressure_bar = _to_bar(raw_pressure * pressure_coefficient, pressure_unit)
    liquid_temperature_unit = data.units.get(liquid_col, "") or "°C"
    temperature_c = _to_celsius(raw_liquid_temperature, liquid_temperature_unit)
    gas_temperature_unit = (
        data.units.get(gas_col, "") if gas_col is not None else liquid_temperature_unit
    ) or "°C"
    gas_temperature_c = _to_celsius(raw_gas_temperature, gas_temperature_unit)

    # Фильтрация аномальных и нефизичных точек.
    finite_mask = (
        np.isfinite(time_hours)
        & np.isfinite(pressure_bar)
        & np.isfinite(temperature_c)
        & np.isfinite(gas_temperature_c)
    )
    valid_mask = (
        finite_mask
        & (pressure_bar > 0.0)
        & (temperature_c > -273.15)
        & (gas_temperature_c > -273.15)
    )
    n_total = len(pressure_bar)
    n_valid = int(valid_mask.sum())
    if n_valid < n_total:
        logger.warning(
            "Отфильтровано %d некорректных точек из %d",
            n_total - n_valid,
            n_total,
        )
        time_hours = time_hours[valid_mask]
        pressure_bar = pressure_bar[valid_mask]
        temperature_c = temperature_c[valid_mask]
        gas_temperature_c = gas_temperature_c[valid_mask]

    if n_valid == 0:
        raise ValueError(
            "Нет корректных точек: нужны конечные время/температура, "
            "давление > 0 и температура выше абсолютного нуля"
        )

    # Calculations and injection detection require chronological, unique
    # samples. The file parser already guarantees this; keeping the invariant
    # here also protects programmatic callers that construct ExperimentalData.
    order = np.argsort(time_hours, kind="stable")
    time_hours = time_hours[order]
    pressure_bar = pressure_bar[order]
    temperature_c = temperature_c[order]
    gas_temperature_c = gas_temperature_c[order]
    if len(time_hours) > 1 and bool(np.any(np.diff(time_hours) == 0.0)):
        raise ValueError("Время измерений не должно содержать дубликаты")

    logger.info(
        "Растворимость: P='%s' (%s), %.2f–%.2f бар; Tж %.1f–%.1f °C; Tг %.1f–%.1f °C",
        pressure_col,
        pressure_unit,
        float(pressure_bar.min()),
        float(pressure_bar.max()),
        float(temperature_c.min()),
        float(temperature_c.max()),
        float(gas_temperature_c.min()),
        float(gas_temperature_c.max()),
    )

    # Автоматический порог детектирования подкачек если не задан
    if min_pressure_threshold == 0.0:
        min_pressure_threshold = float(np.median(pressure_bar)) * 0.3
        logger.info("Авто-порог min_pressure_threshold = %.3f бар", min_pressure_threshold)

    V_gas = V_total - V_water
    n = len(time_hours)

    if bool(np.any(temperature_c < SOLUBILITY_MODEL_MIN_T_C)):
        subzero_count = int(np.count_nonzero(temperature_c < SOLUBILITY_MODEL_MIN_T_C))
        model_warnings.append(
            f"В {subzero_count} точках T жидкости ниже 0 °C: модель чистой жидкой воды "
            "использована как гладкая экстраполяция; лёд, соль и состав раствора не заданы."
        )

    # Gas inventory uses the gas sensor; aqueous capacity uses the liquid sensor.
    gas_mol = np.zeros(n)
    max_dissolved = np.zeros(n)
    metastable_gas_points = 0
    for i in range(n):
        P = float(pressure_bar[i])
        liquid_temperature = float(temperature_c[i])
        gas_temperature = float(gas_temperature_c[i])
        try:
            gas_state = peng_robinson_state(P, gas_temperature)
            gas_mol[i] = (
                P
                * 1e5
                * V_gas
                / (gas_state.compressibility_factor * R * (gas_temperature + 273.15))
            )
            max_dissolved[i] = calculate_max_solubility(
                P,
                liquid_temperature,
                m_water,
                gas_temperature_c=gas_temperature,
            )
            if not gas_state.gas_root_is_stable:
                metastable_gas_points += 1
        except (ArithmeticError, ValueError) as exc:
            raise ValueError(f"Ошибка физического расчёта в точке {i}: {exc}") from exc

        if not math.isfinite(gas_mol[i]) or not math.isfinite(max_dissolved[i]):
            raise ValueError(f"Расчёт дал неконечный результат в точке {i}")

    if metastable_gas_points:
        model_warnings.append(
            f"В {metastable_gas_points} точках газовый корень CO₂ метастабилен: "
            "возможна конденсация, поэтому PVT-оценка газовой фазы неоднозначна."
        )

    # Detect injections on physical time, not on a sampling-dependent row count.
    validated_injection_threshold = _finite_float(injection_threshold, "Порог подкачки")
    validated_min_pressure = _finite_float(
        min_pressure_threshold,
        "Минимальное давление",
    )
    validated_legacy_spacing = _non_negative_int(
        min_time_between_injections,
        "Минимальный интервал между подкачками",
    )
    if validated_injection_threshold < 0.0 or validated_min_pressure < 0.0:
        raise ValueError("Пороги детектора подкачек не могут быть отрицательными")
    injection_windows = _detect_injection_windows(
        pressure_bar,
        threshold=validated_injection_threshold,
        min_time_between_injections=validated_legacy_spacing,
        min_pressure_threshold=validated_min_pressure,
        time_hours=time_hours,
        min_time_between_injections_hours=min_time_between_injections_hours,
    )
    injection_indices = [start for start, _end in injection_windows]
    injection_end_by_start = {start: end for start, end in injection_windows}

    # Conservative inventory estimate.  Before the first detected injection,
    # the closed-stage inventory must be at least the largest observed gas
    # inventory in that stage.  At each injection we add only the gas-phase
    # increase across the complete grouped pressure jump.
    injected = np.zeros(n)
    total = np.zeros(n)
    first_injection_start = injection_windows[0][0] if injection_windows else n
    initial_stage_stop = max(1, first_injection_start)
    total[0] = float(np.max(gas_mol[:initial_stage_stop]))

    for i in range(1, n):
        total[i] = total[i - 1]
        injection_end = injection_end_by_start.get(i)
        if injection_end is None:
            continue
        gas_before = gas_mol[i - 1]
        peak_gas_during_injection = float(np.max(gas_mol[i : injection_end + 1]))
        injected[i] = max(0.0, peak_gas_during_injection - gas_before)
        total[i] += injected[i]

    # Explicit phase allocation.  A negative residual is retained instead of
    # changing the inventory silently; it signals an undetected input, volume
    # error or incompatible sensor data.  Positive excess above the aqueous
    # capacity is retained as an unresolved phase (hydrate/free condensed CO2
    # cannot be distinguished from P and T alone).
    available_non_gas = total - gas_mol
    dissolved = np.minimum(np.maximum(available_non_gas, 0.0), max_dissolved)
    unresolved = np.maximum(available_non_gas - dissolved, 0.0)
    mass_balance_residual = total - gas_mol - dissolved - unresolved

    with np.errstate(divide="ignore", invalid="ignore"):
        saturation_pct = np.where(
            max_dissolved > 0,
            dissolved / max_dissolved * 100.0,
            0.0,
        )
    saturation_pct = np.clip(saturation_pct, 0.0, 100.0)

    negative_residual = float(max(0.0, -float(np.min(mass_balance_residual))))
    if negative_residual > 1e-9:
        model_warnings.append(
            "Обнаружен дефицит баланса до "
            f"{negative_residual:.3e} моль: возможны недетектированная плавная подача, "
            "неверный свободный объём или погрешность датчиков."
        )
    if float(np.max(unresolved)) > 1e-9:
        model_warnings.append(
            "Часть CO₂ выше равновесной растворимости сохранена как «неразрешённая фаза»; "
            "она не объявляется гидратом без независимого фазового измерения."
        )

    logger.info(
        "Расчёт растворимости завершён: %d точек, %d подкачек",
        n,
        len(injection_indices),
    )

    return SolubilityResult(
        time_hours=time_hours,
        pressure_bar=pressure_bar,
        temperature_c=temperature_c,
        dissolved_mol=dissolved,
        max_dissolved_mol=max_dissolved,
        gas_mol=gas_mol,
        total_mol=total,
        saturation_pct=saturation_pct,
        injection_indices=injection_indices,
        gas_temperature_c=gas_temperature_c,
        injected_mol=injected,
        unresolved_mol=unresolved,
        mass_balance_residual_mol=mass_balance_residual,
        model_warnings=model_warnings,
    )


def _normalized_channel_name(value: str) -> str:
    """Normalize a column label for exact scientific-role matching."""
    return "".join(character for character in value.casefold() if character.isalnum())


def _resolve_measurement_column(
    data: ExperimentalData,
    *,
    label: str,
    exact_names: set[str],
    name_token_groups: tuple[tuple[str, ...], ...],
    required: bool = True,
) -> str | None:
    """Return one unambiguous measurement column or raise a clear error."""
    normalized_token_groups = tuple(
        tuple(_normalized_channel_name(token) for token in group) for group in name_token_groups
    )
    normalized_exact_names = {_normalized_channel_name(name) for name in exact_names}
    candidates = []
    for name in data.series:
        normalized_name = _normalized_channel_name(name)
        if any(
            all(token in normalized_name for token in group) for group in normalized_token_groups
        ):
            candidates.append(name)
    if not candidates:
        if not required:
            return None
        raise ValueError(f"Колонка {label} не найдена в данных")

    exact_matches = [
        name for name in candidates if _normalized_channel_name(name) in normalized_exact_names
    ]
    if len(exact_matches) == 1:
        return exact_matches[0]
    if len(candidates) == 1:
        return candidates[0]

    ambiguous = exact_matches if exact_matches else candidates
    preview = ", ".join(ambiguous[:5])
    tail = "…" if len(ambiguous) > 5 else ""
    raise ValueError(
        f"Неоднозначно задана колонка {label}: {preview}{tail}. "
        "Оставьте один подходящий канал или задайте ему стандартное имя."
    )


__all__ = [
    "PengRobinsonState",
    "SolubilityResult",
    "analyze_solubility",
    "henry_const",
    "co2_saturation_pressure_bar",
    "peng_robinson_state",
    "water_vapor_pressure_bar",
    "calculate_max_solubility",
    "calculate_gas_phase_moles",
    "n_from_peng_robinson",
    "n_from_berthelot",
    "detect_injection_events",
    "V_TOTAL_DEFAULT",
    "V_WATER_DEFAULT",
    "M_WATER_DEFAULT",
    "liters_to_cubic_meters",
]
