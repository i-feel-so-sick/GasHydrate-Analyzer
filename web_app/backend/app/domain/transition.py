"""
Расчёт массопереноса в газовый гидрат (ТЗ §7).

Модуль реализует методику «Измерение газа и жидкости, перешедшего в гидрат»:
по двум точкам (начало и конец процесса) с показаниями давления и температуры
вычисляется масса газа, перешедшего в гидрат ($\\Delta m$), массовая доля
газа в гидрате ($K_g$), масса образовавшегося гидрата ($m_h$) и доля
раствора в нём ($K_s$).

Функция :func:`compute_transition` — чистая и без сайд-эффектов, целиком
тестируется юнит-тестами. Расчёт массы газа выполнен через прямой баланс
идеального газа между начальной и конечной точками; это та же физическая
модель, но без деления на ``ΔT``, которое делает расчёт неустойчивым и
меняет знак при нормальном падении давления.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

from app.domain.errors import ValidationError
from app.domain.gas import Gas
from app.domain.solution import Solution

#: Универсальная газовая постоянная, Дж/(моль·К).
GAS_CONSTANT_R: Final[float] = 8.314

#: Коэффициент перевода давления из выгрузки датчика в Па.
#: Лабораторный датчик на 10 МПа экспортирует давление в десятых долях бара:
#: значение ``194.589`` в таблице означает ``19.4589 бар``. Поэтому
#: ``P_Pa = P_sensor * 0.1 бар * 100000 Па/бар = P_sensor * 10000``.
PRESSURE_SENSOR_TO_PA: Final[float] = 10000.0

#: Сдвиг между Цельсием и Кельвином.
CELSIUS_TO_KELVIN: Final[float] = 273.15


@dataclass(frozen=True)
class TransitionInputs:
    """Входные данные для расчёта массопереноса (§7.1–§7.7).

    Все значения — в «пользовательских» единицах: массы в граммах, давление
    в единицах выгрузки датчика (0.1 бар), температура в °C. Перевод в СИ
    происходит внутри ``compute_transition``.

    Attributes:
        gas: Газ-гидратообразователь (чистый или смесь).
        solution: Раствор в реакторе (вода или раствор электролита).
        reactor_volume_m3: Объём реактора $V_{reactor}$, м³.
        stoichiometric_number: Стехиометрическое число гидратации $N$
            (ТЗ §7.14).
        m_s_g: Масса залитого раствора, г (ТЗ §7.1).
        m_g_g: Масса закачанного газа, г (ТЗ §7.2).
        P_ini_sensor: Начальное давление из таблицы, где 1 ед. = 0.1 бар
            (в точке §7.4).
        T_ini_C: Начальная температура, °C.
        P_fin_sensor: Конечное давление из таблицы, где 1 ед. = 0.1 бар
            (в точке §7.6).
        T_fin_C: Конечная температура, °C.
    """

    gas: Gas
    solution: Solution
    reactor_volume_m3: float
    stoichiometric_number: float
    m_s_g: float
    m_g_g: float
    P_ini_sensor: float
    T_ini_C: float
    P_fin_sensor: float
    T_fin_C: float


@dataclass(frozen=True)
class TransitionResult:
    """Результат расчёта массопереноса (§7.3–§7.16).

    Содержит все промежуточные величины для отображения чек-листа методики.

    Attributes:
        M_s_kg: Масса раствора в СИ, кг (§7.3).
        M_g_kg: Масса газа в СИ, кг (§7.3).
        P_ini_Pa: Начальное давление в СИ, Па (§7.5).
        P_fin_Pa: Конечное давление в СИ, Па (§7.7).
        T_ini_K: Начальная температура в СИ, К (§7.5).
        T_fin_K: Конечная температура в СИ, К (§7.7).
        delta_P_Pa: Разность давления $\\Delta P = P_{fin} - P_{ini}$, Па
            (§7.8). Для процесса гидратообразования ожидается $\\Delta P < 0$.
        delta_T_K: Разность температуры $\\Delta T = T_{ini} - T_{fin}$, К
            (§7.9). Ожидается положительной.
        density_solution_kg_m3: Плотность раствора, кг/м³.
        molar_mass_gas_kg_mol: Молярная масса газа, кг/моль.
        molar_mass_solution_kg_mol: Молярная масса раствора (воды), кг/моль.
        V_s_m3: Объём, занятый раствором, м³ (§7.10).
        V_g_m3: Объём, занятый газом, м³ (§7.11).
        delta_m_kg: Масса газа, перешедшего в гидрат, кг (§7.12).
        K_coef: Коэффициент $K$ (§7.14).
        m_h_kg: Масса образовавшегося гидрата, кг (§7.15).
        K_g_percent: Доля газа, перешедшего в гидрат, % (§7.13).
        K_s_percent: Доля раствора, перешедшего в гидрат, % (§7.16).
        warnings: Предупреждения (например, о нефизичных знаках $\\Delta P$).
    """

    M_s_kg: float
    M_g_kg: float
    P_ini_Pa: float
    P_fin_Pa: float
    T_ini_K: float
    T_fin_K: float
    delta_P_Pa: float
    delta_T_K: float
    density_solution_kg_m3: float
    molar_mass_gas_kg_mol: float
    molar_mass_solution_kg_mol: float
    V_s_m3: float
    V_g_m3: float
    delta_m_kg: float
    K_coef: float
    m_h_kg: float
    K_g_percent: float
    K_s_percent: float
    warnings: tuple[str, ...] = ()


def compute_transition(inputs: TransitionInputs) -> TransitionResult:
    """Посчитать массоперенос в гидрат по методике §7.

    Порядок вычислений строго соответствует пунктам ТЗ §7.3–§7.16.

    Args:
        inputs: Упакованные входные параметры эксперимента.

    Returns:
        :class:`TransitionResult` со всеми промежуточными и итоговыми
        величинами.

    Raises:
        ValidationError: Если нарушены физические ограничения:
            массы неположительны, объём реактора неположителен,
            абсолютная температура/давление неположительны, $V_g \\le 0$
            (раствор заполнил реактор целиком), или стехиометрическое число
            $N \\le 0$.
    """
    _validate(inputs)

    # §7.3: массы в СИ (г → кг).
    M_s_kg = inputs.m_s_g / 1000.0
    M_g_kg = inputs.m_g_g / 1000.0

    # §7.5 / §7.7: давление и температура в СИ.
    P_ini_Pa = inputs.P_ini_sensor * PRESSURE_SENSOR_TO_PA
    P_fin_Pa = inputs.P_fin_sensor * PRESSURE_SENSOR_TO_PA
    T_ini_K = inputs.T_ini_C + CELSIUS_TO_KELVIN
    T_fin_K = inputs.T_fin_C + CELSIUS_TO_KELVIN

    converted_state = {
        "P_ini_Pa": P_ini_Pa,
        "P_fin_Pa": P_fin_Pa,
        "T_ini_K": T_ini_K,
        "T_fin_K": T_fin_K,
    }
    non_finite_state = [name for name, value in converted_state.items() if not math.isfinite(value)]
    if non_finite_state:
        raise ValidationError(
            "Перевод давления/температуры в СИ дал NaN или бесконечность: "
            + ", ".join(non_finite_state)
        )

    # §7.8 / §7.9: разности.
    delta_P_Pa = P_fin_Pa - P_ini_Pa
    delta_T_K = T_ini_K - T_fin_K

    if P_ini_Pa <= 0 or P_fin_Pa <= 0:
        raise ValidationError(
            "Давление в обеих точках должно быть положительным "
            f"(P_ini={inputs.P_ini_sensor}, P_fin={inputs.P_fin_sensor})"
        )
    if T_ini_K <= 0 or T_fin_K <= 0:
        raise ValidationError(
            "Температура в Кельвинах должна быть положительной "
            f"(T_ini={inputs.T_ini_C}°C, T_fin={inputs.T_fin_C}°C)"
        )

    density_solution = inputs.solution.density_kg_m3
    mu_gas = inputs.gas.molar_mass
    mu_solution = inputs.solution.molar_mass

    # §7.10 / §7.11: объёмы.
    V_s_m3 = M_s_kg / density_solution
    V_g_m3 = inputs.reactor_volume_m3 - V_s_m3

    if V_g_m3 <= 0:
        raise ValidationError(
            "Объём газовой фазы V_g должен быть положительным; "
            f"V_reactor={inputs.reactor_volume_m3} м³, V_s={V_s_m3:.6f} м³"
        )

    # §7.12: масса газа, перешедшего в гидрат.
    #
    # Физически это разность массы газа в свободной газовой фазе:
    # Δm = μ * V_g/R * (P_ini/T_ini - P_fin/T_fin).
    # При нормальном гидратообразовании n_fin < n_ini, поэтому Δm > 0.
    delta_m_kg = V_g_m3 * mu_gas / GAS_CONSTANT_R * (P_ini_Pa / T_ini_K - P_fin_Pa / T_fin_K)

    # §7.13: доля газа, перешедшего в гидрат.
    K_g_percent = delta_m_kg * 100.0 / M_g_kg

    # §7.14: коэффициент K.
    N = inputs.stoichiometric_number
    hydrate_molar_mass = mu_gas + N * mu_solution
    if not math.isfinite(hydrate_molar_mass) or hydrate_molar_mass <= 0:
        raise ValidationError(
            "Молярная масса гидрата должна быть конечной и положительной; "
            "проверьте N и молярные массы"
        )
    K_coef = mu_gas / hydrate_molar_mass
    if not math.isfinite(K_coef) or K_coef <= 0:
        raise ValidationError(
            "Коэффициент K должен быть конечным и положительным; проверьте N и молярные массы"
        )

    # §7.15: масса образовавшегося гидрата.
    m_h_kg = delta_m_kg / K_coef

    # §7.16: доля раствора, перешедшего в гидрат.
    K_s_percent = m_h_kg * 100.0 / M_s_kg

    calculated = {
        "M_s_kg": M_s_kg,
        "M_g_kg": M_g_kg,
        "P_ini_Pa": P_ini_Pa,
        "P_fin_Pa": P_fin_Pa,
        "T_ini_K": T_ini_K,
        "T_fin_K": T_fin_K,
        "delta_P_Pa": delta_P_Pa,
        "delta_T_K": delta_T_K,
        "density_solution_kg_m3": density_solution,
        "molar_mass_gas_kg_mol": mu_gas,
        "molar_mass_solution_kg_mol": mu_solution,
        "V_s_m3": V_s_m3,
        "V_g_m3": V_g_m3,
        "delta_m_kg": delta_m_kg,
        "K_coef": K_coef,
        "m_h_kg": m_h_kg,
        "K_g_percent": K_g_percent,
        "K_s_percent": K_s_percent,
    }
    non_finite = [name for name, value in calculated.items() if not math.isfinite(value)]
    if non_finite:
        raise ValidationError(
            "Расчёт дал NaN или бесконечность для величин: " + ", ".join(non_finite)
        )

    warnings: list[str] = []
    if delta_P_Pa >= 0:
        warnings.append(
            "ΔP ≥ 0: давление не упало — проверьте, что выбрана точка конца "
            "процесса после стабилизации гидратообразования."
        )
    if delta_T_K <= 0:
        warnings.append(
            "ΔT ≤ 0: конечная температура не ниже начальной. Расчёт выполнен "
            "по балансу P/T, но проверьте порядок и смысл выбранных точек."
        )
    if delta_m_kg <= 0:
        warnings.append(
            "Δm ≤ 0: расчёт даёт неположительную массу газа в гидрате. "
            "Проверьте корректность выбранных точек и знак ΔP."
        )
    if K_g_percent > 100:
        warnings.append(
            "K_g > 100%: расчётная масса газа в гидрате превышает введённую "
            "массу газа. Проверьте объём реактора, массы и выбранные точки."
        )
    if K_s_percent > 100:
        warnings.append(
            "K_s > 100%: расчётная масса гидрата превышает массу раствора. "
            "Проверьте исходные параметры и выбранные точки."
        )
    if m_h_kg > M_s_kg + M_g_kg:
        warnings.append(
            "m_h превышает суммарную загруженную массу раствора и газа; "
            "результат физически несогласован с материальным балансом."
        )

    return TransitionResult(
        M_s_kg=M_s_kg,
        M_g_kg=M_g_kg,
        P_ini_Pa=P_ini_Pa,
        P_fin_Pa=P_fin_Pa,
        T_ini_K=T_ini_K,
        T_fin_K=T_fin_K,
        delta_P_Pa=delta_P_Pa,
        delta_T_K=delta_T_K,
        density_solution_kg_m3=density_solution,
        molar_mass_gas_kg_mol=mu_gas,
        molar_mass_solution_kg_mol=mu_solution,
        V_s_m3=V_s_m3,
        V_g_m3=V_g_m3,
        delta_m_kg=delta_m_kg,
        K_coef=K_coef,
        m_h_kg=m_h_kg,
        K_g_percent=K_g_percent,
        K_s_percent=K_s_percent,
        warnings=tuple(warnings),
    )


def _validate(inputs: TransitionInputs) -> None:
    """Проверить базовые инварианты входных данных.

    Args:
        inputs: Параметры эксперимента.

    Raises:
        ValidationError: При нарушении любого из инвариантов.
    """
    numeric_inputs = {
        "reactor_volume_m3": inputs.reactor_volume_m3,
        "stoichiometric_number": inputs.stoichiometric_number,
        "m_s_g": inputs.m_s_g,
        "m_g_g": inputs.m_g_g,
        "P_ini_sensor": inputs.P_ini_sensor,
        "T_ini_C": inputs.T_ini_C,
        "P_fin_sensor": inputs.P_fin_sensor,
        "T_fin_C": inputs.T_fin_C,
        "molar_mass_gas": inputs.gas.molar_mass,
        "density_solution": inputs.solution.density_kg_m3,
        "molar_mass_solution": inputs.solution.molar_mass,
    }
    non_finite = [name for name, value in numeric_inputs.items() if not math.isfinite(value)]
    if non_finite:
        raise ValidationError(
            "Входные данные содержат NaN или бесконечность: " + ", ".join(non_finite)
        )

    if inputs.m_s_g <= 0:
        raise ValidationError(
            f"Масса раствора должна быть положительной, получено {inputs.m_s_g} г"
        )
    if inputs.m_g_g <= 0:
        raise ValidationError(f"Масса газа должна быть положительной, получено {inputs.m_g_g} г")
    if inputs.reactor_volume_m3 <= 0:
        raise ValidationError(
            f"Объём реактора должен быть положительным, получено {inputs.reactor_volume_m3} м³"
        )
    if inputs.stoichiometric_number <= 0:
        raise ValidationError(
            "Стехиометрическое число N должно быть положительным, получено "
            f"{inputs.stoichiometric_number}"
        )

    positive_properties = {
        "молярная масса газа": inputs.gas.molar_mass,
        "плотность раствора": inputs.solution.density_kg_m3,
        "молярная масса раствора": inputs.solution.molar_mass,
    }
    invalid_properties = [name for name, value in positive_properties.items() if value <= 0]
    if invalid_properties:
        raise ValidationError(
            "Физические свойства должны быть положительными: " + ", ".join(invalid_properties)
        )


__all__ = [
    "CELSIUS_TO_KELVIN",
    "GAS_CONSTANT_R",
    "PRESSURE_SENSOR_TO_PA",
    "TransitionInputs",
    "TransitionResult",
    "compute_transition",
]
