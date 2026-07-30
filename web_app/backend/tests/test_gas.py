"""Юнит-тесты для модуля :mod:`app.domain.gas`."""

from __future__ import annotations

import math

import pytest
from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.domain.gas import GasMixture
from app.domain.gas import PureGas
from app.domain.gas import resolve_gas


class TestPureGas:
    """Тесты чистых газов из справочника ТЗ §2."""

    @pytest.mark.parametrize(
        "key, expected_mu",
        [
            ("co2", 0.04401),
            ("r134a", 0.10203),
            ("r32", 0.05202),
            ("sf6", 0.14605),
        ],
    )
    def test_molar_mass_matches_spec(self, key: str, expected_mu: float) -> None:
        gas = resolve_gas(key)
        assert isinstance(gas, PureGas)
        assert gas.molar_mass == pytest.approx(expected_mu)
        assert gas.is_mixture is False

    def test_fraction_on_pure_gas_raises(self) -> None:
        with pytest.raises(ValidationError):
            resolve_gas("co2", fraction_a=0.5)

    def test_default_stoichiometry_matches_structure(self) -> None:
        assert resolve_gas("co2").default_stoichiometric_number == pytest.approx(5.75)
        assert resolve_gas("sf6").default_stoichiometric_number == pytest.approx(17.0)


class TestGasMixture:
    """Тесты бинарных смесей (ТЗ §2.5–§2.6)."""

    def test_default_mixture_is_fifty_fifty(self) -> None:
        mix = resolve_gas("mix_sf6_co2")
        assert isinstance(mix, GasMixture)
        assert mix.fraction_a == 0.5
        expected = 0.5 * 0.14605 + 0.5 * 0.04401
        assert math.isclose(mix.molar_mass, expected, rel_tol=1e-12)

    def test_custom_fraction(self) -> None:
        mix = resolve_gas("mix_r134a_co2", fraction_a=0.2)
        assert isinstance(mix, GasMixture)
        expected = 0.2 * 0.10203 + 0.8 * 0.04401
        assert math.isclose(mix.molar_mass, expected, rel_tol=1e-12)
        assert mix.fraction_b == pytest.approx(0.8)
        assert mix.default_stoichiometric_number == pytest.approx(0.2 * 17.0 + 0.8 * 5.75)

    @pytest.mark.parametrize("bad_fraction", [-0.01, 1.01, 2.0])
    def test_invalid_fraction_raises(self, bad_fraction: float) -> None:
        with pytest.raises(ValidationError):
            resolve_gas("mix_sf6_co2", fraction_a=bad_fraction)


class TestRegistry:
    """Покрытие ключевых поведений фабрики."""

    def test_unknown_key_raises_not_found(self) -> None:
        with pytest.raises(NotFoundError):
            resolve_gas("helium")
