"""Юнит-тесты для модуля :mod:`app.domain.solution`."""

from __future__ import annotations

import math

import pytest
from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.domain.solution import WATER_DENSITY
from app.domain.solution import PureWater
from app.domain.solution import SolutionWithElectrolyte
from app.domain.solution import resolve_solution


class TestPureWater:
    """Тесты чистой воды."""

    def test_density_equals_water_constant(self) -> None:
        assert PureWater().density_kg_m3 == WATER_DENSITY

    def test_describe_contains_type(self) -> None:
        assert PureWater().describe()["type"] == "pure_water"


class TestSolutionWithElectrolyte:
    """Тесты раствора электролита."""

    def test_zero_fraction_returns_water_density(self) -> None:
        solution = resolve_solution("nacl", mass_fraction=0.0)
        assert solution.density_kg_m3 == WATER_DENSITY

    def test_nacl_3_percent_density(self) -> None:
        """Формула идеального смешения: ρ_NaCl=2160, w=0.03.

        ρ = 1 / (0.03/2160 + 0.97/1000) ≈ 1016.375.
        """
        solution = resolve_solution("nacl", mass_fraction=0.03)
        assert isinstance(solution, SolutionWithElectrolyte)
        expected = 1.0 / (0.03 / 2160.0 + 0.97 / 1000.0)
        assert math.isclose(solution.density_kg_m3, expected, rel_tol=1e-12)

    def test_nacl_3_percent_effective_molar_mass(self) -> None:
        solution = resolve_solution("nacl", mass_fraction=0.03)
        expected = 1.0 / (0.03 / 0.05844 + 0.97 / 0.01802)
        assert math.isclose(solution.molar_mass, expected, rel_tol=1e-12)

    def test_licl_10_percent_density(self) -> None:
        solution = resolve_solution("licl", mass_fraction=0.10)
        expected = 1.0 / (0.10 / 2070.0 + 0.90 / 1000.0)
        assert math.isclose(solution.density_kg_m3, expected, rel_tol=1e-12)

    def test_invalid_fraction_raises(self) -> None:
        with pytest.raises(ValidationError):
            resolve_solution("nacl", mass_fraction=-0.1)
        with pytest.raises(ValidationError):
            resolve_solution("nacl", mass_fraction=1.5)

    def test_missing_fraction_raises(self) -> None:
        with pytest.raises(ValidationError):
            resolve_solution("nacl")


class TestResolveSolution:
    """Тесты фабрики ``resolve_solution``."""

    def test_none_key_is_pure_water(self) -> None:
        assert isinstance(resolve_solution(None), PureWater)

    def test_explicit_none_string_is_pure_water(self) -> None:
        assert isinstance(resolve_solution("none"), PureWater)

    def test_unknown_key_raises_not_found(self) -> None:
        with pytest.raises(NotFoundError):
            resolve_solution("unknown_salt", mass_fraction=0.01)
