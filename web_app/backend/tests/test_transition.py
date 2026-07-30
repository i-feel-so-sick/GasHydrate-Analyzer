"""
Юнит-тесты расчёта массопереноса ТЗ §7.

Сценарии покрывают:

* референсный случай (CO₂, чистая вода) — независимый ручной расчёт;
* раствор электролита (NaCl 3%) — плотность влияет на $V_s$ и $V_g$;
* бинарная смесь газов (SF₆+CO₂ 30/70) — проверка $\\mu_{mix}$ в ядре;
* инварианты: ΔT > 0, $V_g > 0$, массы и $N$ положительны.
"""

from __future__ import annotations

from typing import Any

import pytest
from app.domain.errors import ValidationError
from app.domain.gas import resolve_gas
from app.domain.solution import PureWater
from app.domain.solution import resolve_solution
from app.domain.transition import CELSIUS_TO_KELVIN
from app.domain.transition import GAS_CONSTANT_R
from app.domain.transition import PRESSURE_SENSOR_TO_PA
from app.domain.transition import TransitionInputs
from app.domain.transition import compute_transition


def _baseline_inputs(**overrides: Any) -> TransitionInputs:
    """Общая заготовка параметров для тестов; override по ключу."""
    base = dict(
        gas=resolve_gas("co2"),
        solution=PureWater(),
        reactor_volume_m3=1.0e-3,
        stoichiometric_number=6.0,
        m_s_g=100.0,
        m_g_g=10.0,
        P_ini_sensor=300.0,
        T_ini_C=20.0,
        P_fin_sensor=250.0,
        T_fin_C=5.0,
    )
    base.update(overrides)
    return TransitionInputs(**base)  # type: ignore[arg-type]


class TestBaseline:
    """Референсный случай — сверка каждой формулы §7.3–§7.16."""

    def test_matches_hand_calculation(self) -> None:
        inputs = _baseline_inputs()
        result = compute_transition(inputs)

        # §7.3
        assert result.M_s_kg == pytest.approx(0.1)
        assert result.M_g_kg == pytest.approx(0.01)
        # §7.5 / §7.7
        assert result.P_ini_Pa == pytest.approx(3_000_000.0)
        assert result.P_fin_Pa == pytest.approx(2_500_000.0)
        assert result.T_ini_K == pytest.approx(293.15)
        assert result.T_fin_K == pytest.approx(278.15)
        # §7.8 / §7.9
        assert result.delta_P_Pa == pytest.approx(-500_000.0)
        assert result.delta_T_K == pytest.approx(15.0)
        # §7.10 / §7.11
        assert result.V_s_m3 == pytest.approx(1.0e-4)
        assert result.V_g_m3 == pytest.approx(9.0e-4)
        # §7.12: масса газа по балансу свободной газовой фазы.
        mu = 0.04401
        delta_m_expected = (
            9.0e-4 * mu / GAS_CONSTANT_R * (3_000_000.0 / 293.15 - 2_500_000.0 / 278.15)
        )
        assert result.delta_m_kg == pytest.approx(delta_m_expected, rel=1e-12)
        assert result.delta_m_kg > 0
        # §7.13
        assert result.K_g_percent == pytest.approx(delta_m_expected * 100.0 / 0.01, rel=1e-12)
        # §7.14
        K_expected = mu / (mu + 6.0 * 0.01802)
        assert result.K_coef == pytest.approx(K_expected, rel=1e-12)
        # §7.15
        assert result.m_h_kg == pytest.approx(delta_m_expected / K_expected, rel=1e-12)
        # §7.16
        assert result.K_s_percent == pytest.approx(result.m_h_kg * 100.0 / 0.1, rel=1e-12)


class TestElectrolyteAffectsVolumes:
    """Раствор с электролитом уменьшает $V_s$ → увеличивает $V_g$."""

    def test_nacl_solution_increases_gas_volume(self) -> None:
        pure_result = compute_transition(_baseline_inputs())
        nacl_result = compute_transition(
            _baseline_inputs(solution=resolve_solution("nacl", mass_fraction=0.05))
        )
        assert nacl_result.density_solution_kg_m3 > 1000.0
        assert nacl_result.V_s_m3 < pure_result.V_s_m3
        assert nacl_result.V_g_m3 > pure_result.V_g_m3


class TestGasMixture:
    """Ядро корректно подхватывает $\\mu_{mix}$ смеси."""

    def test_mixture_uses_effective_molar_mass(self) -> None:
        mix = resolve_gas("mix_sf6_co2", fraction_a=0.3)
        result = compute_transition(_baseline_inputs(gas=mix))
        assert result.molar_mass_gas_kg_mol == pytest.approx(mix.molar_mass)


class TestValidation:
    """Проверка инвариантов входных данных."""

    def test_delta_t_non_positive_warns(self) -> None:
        result = compute_transition(_baseline_inputs(T_ini_C=5.0, T_fin_C=20.0))
        assert any("ΔT" in warning for warning in result.warnings)

    def test_equal_temperatures_allowed(self) -> None:
        result = compute_transition(_baseline_inputs(T_fin_C=20.0))
        assert result.delta_T_K == pytest.approx(0.0)
        assert any("ΔT" in warning for warning in result.warnings)

    def test_negative_mass_raises(self) -> None:
        with pytest.raises(ValidationError, match="раствора"):
            compute_transition(_baseline_inputs(m_s_g=-1.0))

    def test_negative_gas_mass_raises(self) -> None:
        with pytest.raises(ValidationError, match="газа"):
            compute_transition(_baseline_inputs(m_g_g=0.0))

    def test_reactor_volume_too_small_raises(self) -> None:
        with pytest.raises(ValidationError, match="V_g"):
            compute_transition(_baseline_inputs(reactor_volume_m3=1.0e-5))

    def test_non_positive_N_raises(self) -> None:
        with pytest.raises(ValidationError, match="N"):
            compute_transition(_baseline_inputs(stoichiometric_number=0.0))


class TestWarnings:
    """Мягкие предупреждения: не блокируют расчёт, но помогают диагностике."""

    def test_positive_delta_p_triggers_warning(self) -> None:
        result = compute_transition(_baseline_inputs(P_ini_sensor=250.0, P_fin_sensor=300.0))
        assert any("ΔP" in warning for warning in result.warnings)

    def test_impossible_mass_percentages_trigger_warnings(self) -> None:
        result = compute_transition(
            _baseline_inputs(
                m_s_g=1.0,
                m_g_g=0.001,
                P_fin_sensor=50.0,
            )
        )

        assert result.K_g_percent > 100
        assert result.K_s_percent > 100
        assert result.m_h_kg > result.M_s_kg + result.M_g_kg
        assert any("K_g > 100%" in warning for warning in result.warnings)
        assert any("K_s > 100%" in warning for warning in result.warnings)
        assert any("материальным балансом" in warning for warning in result.warnings)


class TestUnitsSanity:
    """Проверка, что используемые константы стабильны."""

    def test_pressure_sensor_to_pa_is_10000(self) -> None:
        assert PRESSURE_SENSOR_TO_PA == 10000.0

    def test_celsius_to_kelvin_offset(self) -> None:
        assert CELSIUS_TO_KELVIN == pytest.approx(273.15)
