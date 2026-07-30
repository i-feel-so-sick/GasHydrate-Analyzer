"""
CO2 solubility analysis engine.

Портирован напрямую из блокнота solubility.ipynb.
Считает растворённый CO2, моли в газовой фазе (уравнение Бертло),
максимальную растворимость (закон Генри) и степень насыщения.
Также детектирует события подкачки газа по скачкам давления.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from dataclasses import field
from typing import List

import numpy as np
from scipy.optimize import fsolve

from visualize_app.models import ExperimentalData
from visualize_app.utils.pressure_units import convert_pressure_value
from visualize_app.utils.pressure_units import normalize_pressure_unit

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


# ---------------------------------------------------------------------------
# Физика (точная копия функций из блокнота)
# ---------------------------------------------------------------------------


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


def calculate_max_solubility(P_bar: float, T_celsius: float, m_water: float) -> float:
    """Максимальное количество растворённого CO2 (моль) по закону Генри."""
    P_bar = _finite_float(P_bar, "Давление")
    m_water = _finite_float(m_water, "Масса воды")
    if P_bar < 0:
        raise ValueError("Давление не может быть отрицательным")
    if m_water <= 0:
        raise ValueError("Масса воды должна быть больше 0")
    k_H = henry_const(T_celsius)
    C_max = k_H * P_bar  # моль/кг
    n_max = C_max * m_water  # моль
    if not math.isfinite(n_max):
        raise ValueError("Максимальная растворимость получилась неконечной")
    return n_max


def calculate_gas_phase_moles(P_bar: float, T_celsius: float, V_gas: float) -> float:
    """Моли CO2 в газовой фазе (уравнение Бертло)."""
    return n_from_berthelot(P_bar, T_celsius, V_gas)


def detect_injection_events(
    pressures: np.ndarray,
    threshold: float = 0.5,
    min_time_between_injections: int = 1000,
    min_pressure_threshold: float = 10.0,
) -> List[int]:
    """
    Определяет индексы подкачки газа по резким скачкам давления.

    Args:
        pressures: массив давления в барах
        threshold: минимальный скачок давления (бар) для детектирования подкачки
        min_time_between_injections: минимальное количество точек между подкачками
        min_pressure_threshold: минимальное давление (бар), ниже которого скачки игнорируются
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
    injection_indices = []
    last_injection_idx = -min_time_between_injections - 1

    for i in range(1, len(pressures)):
        delta_P = pressures[i] - pressures[i - 1]
        current_P = pressures[i]

        if delta_P > threshold and current_P >= min_pressure_threshold:
            if i - last_injection_idx > min_time_between_injections:
                injection_indices.append(i)
                last_injection_idx = i

    return injection_indices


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
    min_pressure_threshold: float = 0.0,
    V_total: float = V_TOTAL_DEFAULT,
    V_water: float = V_WATER_DEFAULT,
    m_water: float = M_WATER_DEFAULT,
    pressure_coefficient: float = 1.0,
) -> SolubilityResult:
    """
    Полный расчёт растворимости CO2 из экспериментальных данных.

    Алгоритм совпадает с analyze_dataframe() из блокнота:
    - давление конвертируется в бары по единицам из data.units
    - аномальные точки с P ≤ 0 фильтруются перед расчётом
    - учитываются события подкачки газа
    - общее количество CO2 накапливается с каждой подкачкой

    Args:
        min_pressure_threshold: минимальное давление (бар) для детектирования подкачек.
            0.0 = автоматически (10% от медианного давления).
    """
    V_total = _finite_float(V_total, "Общий объём")
    V_water = _finite_float(V_water, "Объём воды")
    m_water = _finite_float(m_water, "Масса воды")
    pressure_coefficient = _finite_float(pressure_coefficient, "Коэффициент давления")
    if V_total <= 0 or V_water <= 0 or m_water <= 0:
        raise ValueError("Объёмы и масса воды должны быть больше 0")
    if V_water >= V_total:
        raise ValueError("Объём воды должен быть меньше общего объёма")
    if pressure_coefficient <= 0:
        raise ValueError("Коэффициент давления должен быть больше 0")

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

    try:
        time_hours = np.asarray(data.hours, dtype=float)
        raw_pressure = np.asarray(data.series[pressure_col], dtype=float)
        raw_temperature = np.asarray(data.series[liquid_col], dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("Давление, температура и время должны быть числами") from exc

    if any(array.ndim != 1 for array in (time_hours, raw_pressure, raw_temperature)):
        raise ValueError("Данные для расчёта растворимости должны быть одномерными")
    if len(time_hours) == 0:
        raise ValueError("Нет данных для расчёта растворимости")

    # Конвертация давления в бары
    pressure_unit = data.units.get(pressure_col, "") or "0.1 бар"
    pressure_bar = _to_bar(raw_pressure * pressure_coefficient, pressure_unit)
    temperature_unit = data.units.get(liquid_col, "") or "°C"
    temperature_c = _to_celsius(raw_temperature, temperature_unit)

    # Фильтрация аномальных и нефизичных точек.
    finite_mask = np.isfinite(time_hours) & np.isfinite(pressure_bar) & np.isfinite(temperature_c)
    valid_mask = finite_mask & (pressure_bar > 0.0) & (temperature_c > -273.15)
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
    if len(time_hours) > 1 and bool(np.any(np.diff(time_hours) == 0.0)):
        raise ValueError("Время измерений не должно содержать дубликаты")

    logger.info(
        "Растворимость: колонка '%s' (единица='%s'), диапазон %.2f–%.2f бар; T %.1f–%.1f °C",
        pressure_col,
        pressure_unit,
        float(pressure_bar.min()),
        float(pressure_bar.max()),
        float(temperature_c.min()),
        float(temperature_c.max()),
    )

    # Автоматический порог детектирования подкачек если не задан
    if min_pressure_threshold == 0.0:
        min_pressure_threshold = float(np.median(pressure_bar)) * 0.3
        logger.info("Авто-порог min_pressure_threshold = %.3f бар", min_pressure_threshold)

    V_gas = V_total - V_water
    n = len(time_hours)

    # Вычисляем моли в газовой фазе и максимальную растворимость для каждой точки
    gas_mol = np.zeros(n)
    max_dissolved = np.zeros(n)
    for i in range(n):
        P = float(pressure_bar[i])
        T = float(temperature_c[i])
        try:
            gas_mol[i] = calculate_gas_phase_moles(P, T, V_gas)
            max_dissolved[i] = calculate_max_solubility(P, T, m_water)
        except (ArithmeticError, ValueError) as exc:
            raise ValueError(f"Ошибка физического расчёта в точке {i}: {exc}") from exc

        if not math.isfinite(gas_mol[i]) or not math.isfinite(max_dissolved[i]):
            raise ValueError(f"Расчёт дал неконечный результат в точке {i}")

    # Детектируем подкачки
    injection_indices = detect_injection_events(
        pressure_bar,
        threshold=injection_threshold,
        min_time_between_injections=min_time_between_injections,
        min_pressure_threshold=min_pressure_threshold,
    )
    injection_set = set(injection_indices)

    # Массовый баланс — точная копия логики analyze_dataframe() из блокнота
    dissolved = np.zeros(n)
    total = np.zeros(n)

    if n > 0:
        # Первая точка: газ только что впущен
        total[0] = gas_mol[0]
        dissolved[0] = 0.0  # ещё не успел раствориться

        for i in range(1, n):
            if i in injection_set:
                # Подкачка: оцениваем добавленный газ
                n_gas_prev = gas_mol[i - 1]
                n_dissolved_prev = dissolved[i - 1]
                n_total_prev = total[i - 1]

                available_capacity = max(0.0, max_dissolved[i] - n_dissolved_prev)
                max_dissolution = min(n_gas_prev, available_capacity)
                n_gas_without_injection = n_gas_prev - max_dissolution
                n_added = max(0.0, gas_mol[i] - n_gas_without_injection)

                total[i] = n_total_prev + n_added
            else:
                # Закрытая система — общее количество не меняется
                total[i] = total[i - 1]

            n_diss = total[i] - gas_mol[i]
            n_diss = min(n_diss, max_dissolved[i])
            dissolved[i] = max(0.0, n_diss)

    with np.errstate(divide="ignore", invalid="ignore"):
        saturation_pct = np.where(
            max_dissolved > 0,
            np.minimum(dissolved / max_dissolved * 100.0, 100.0),
            0.0,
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
) -> str:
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
    "SolubilityResult",
    "analyze_solubility",
    "henry_const",
    "calculate_max_solubility",
    "calculate_gas_phase_moles",
    "n_from_berthelot",
    "detect_injection_events",
    "V_TOTAL_DEFAULT",
    "V_WATER_DEFAULT",
    "M_WATER_DEFAULT",
    "liters_to_cubic_meters",
]
