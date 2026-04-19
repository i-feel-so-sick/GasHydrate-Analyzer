"""
Модели растворов и электролитов.

``Solution`` — абстракция над жидкой фазой эксперимента. Реализованы два
варианта: чистая вода и водный раствор электролита с вычислением плотности по
правилу идеального смешения (ТЗ §4):

$$
\\rho_{sol} = \\frac{1}{\\frac{w}{\\rho_{el}} + \\frac{1 - w}{\\rho_{water}}}
$$

где $w$ — массовая доля электролита (0..1), $\\rho_{el}$ — плотность соли,
$\\rho_{water}$ — плотность воды.
"""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any
from typing import ClassVar
from typing import Final

from .errors import NotFoundError
from .errors import ValidationError

#: Плотность чистой воды при нормальных условиях, кг/м³.
WATER_DENSITY: Final[float] = 1000.0

#: Молярная масса воды, кг/моль.
WATER_MOLAR_MASS: Final[float] = 0.01802


class ElectrolyteKey(str, Enum):
    """Ключи справочника электролитов."""

    NONE = "none"
    NACL = "nacl"
    LIOH = "lioh"
    LICL = "licl"


@dataclass(frozen=True)
class Electrolyte:
    """Электролит с фиксированной плотностью (ТЗ §4).

    Attributes:
        key: Ключ в реестре.
        label: Человекочитаемое название (формула).
        density_kg_m3: Плотность сухого электролита, кг/м³.
    """

    key: ElectrolyteKey
    label: str
    density_kg_m3: float


ELECTROLYTE_REGISTRY: dict[ElectrolyteKey, Electrolyte] = {
    ElectrolyteKey.NACL: Electrolyte(key=ElectrolyteKey.NACL, label="NaCl", density_kg_m3=2160.0),
    ElectrolyteKey.LIOH: Electrolyte(key=ElectrolyteKey.LIOH, label="LiOH", density_kg_m3=1460.0),
    ElectrolyteKey.LICL: Electrolyte(key=ElectrolyteKey.LICL, label="LiCl", density_kg_m3=2070.0),
}


class Solution(ABC):
    """Абстрактный водный раствор.

    Знает свою плотность и свою молярную массу (для формулы коэффициента
    $K$ из §7.14). Подклассы переопределяют ``density_kg_m3`` и при
    необходимости ``molar_mass``.
    """

    #: Молярная масса растворителя (воды) по умолчанию, кг/моль.
    DEFAULT_MOLAR_MASS: ClassVar[float] = WATER_MOLAR_MASS

    @property
    @abstractmethod
    def density_kg_m3(self) -> float:
        """Плотность раствора, кг/м³."""

    @property
    def molar_mass(self) -> float:
        """Эффективная молярная масса раствора для формулы $K$ (§7.14).

        По умолчанию — молярная масса воды. Подклассы могут переопределить.
        """
        return self.DEFAULT_MOLAR_MASS

    @abstractmethod
    def describe(self) -> dict[str, Any]:
        """Сериализация параметров раствора для JSON/метаданных."""


class PureWater(Solution):
    """Чистая вода.

    Плотность считается равной :data:`WATER_DENSITY`.
    """

    @property
    def density_kg_m3(self) -> float:
        return WATER_DENSITY

    def describe(self) -> dict[str, Any]:
        return {"type": "pure_water", "density_kg_m3": WATER_DENSITY}


@dataclass(frozen=True)
class SolutionWithElectrolyte(Solution):
    """Водный раствор электролита.

    Плотность рассчитывается по правилу идеального смешения (ТЗ §4):

    $$
    \\rho_{sol} = \\frac{1}{\\frac{w}{\\rho_{el}} + \\frac{1 - w}{\\rho_{water}}}
    $$

    Attributes:
        electrolyte: Электролит из реестра.
        mass_fraction: Массовая доля электролита, $w \\in [0, 1]$.

    Raises:
        ValidationError: Если ``mass_fraction`` вне диапазона [0, 1].
    """

    electrolyte: Electrolyte
    mass_fraction: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.mass_fraction <= 1.0:
            raise ValidationError(
                f"Массовая доля электролита должна быть в [0, 1], получено {self.mass_fraction}"
            )

    @property
    def density_kg_m3(self) -> float:
        w = self.mass_fraction
        if w == 0.0:
            return WATER_DENSITY
        inv = w / self.electrolyte.density_kg_m3 + (1.0 - w) / WATER_DENSITY
        return 1.0 / inv

    def describe(self) -> dict[str, Any]:
        return {
            "type": "solution_with_electrolyte",
            "electrolyte": self.electrolyte.key.value,
            "electrolyte_label": self.electrolyte.label,
            "mass_fraction": self.mass_fraction,
            "density_kg_m3": self.density_kg_m3,
        }


def resolve_solution(
    electrolyte_key: str | None, *, mass_fraction: float | None = None
) -> Solution:
    """Создать ``Solution`` по ключу электролита и массовой доле.

    Args:
        electrolyte_key: Ключ электролита или ``None`` / ``"none"`` для
            чистой воды.
        mass_fraction: Массовая доля электролита (0..1). Обязательна, если
            ``electrolyte_key`` указывает на соль; игнорируется для чистой воды.

    Returns:
        Экземпляр ``PureWater`` или ``SolutionWithElectrolyte``.

    Raises:
        NotFoundError: Если ``electrolyte_key`` не найден в реестре.
        ValidationError: Если ``mass_fraction`` не указана или вне [0, 1].
    """
    if electrolyte_key is None or electrolyte_key == ElectrolyteKey.NONE.value:
        return PureWater()

    try:
        key_enum = ElectrolyteKey(electrolyte_key)
    except ValueError as exc:
        raise NotFoundError(f"Электролит с ключом '{electrolyte_key}' не зарегистрирован") from exc

    electrolyte = ELECTROLYTE_REGISTRY.get(key_enum)
    if electrolyte is None:
        raise NotFoundError(f"Электролит с ключом '{electrolyte_key}' не зарегистрирован")

    if mass_fraction is None:
        raise ValidationError(
            "Для раствора электролита нужно указать массовую долю (mass_fraction)"
        )

    return SolutionWithElectrolyte(electrolyte=electrolyte, mass_fraction=mass_fraction)


__all__ = [
    "ELECTROLYTE_REGISTRY",
    "Electrolyte",
    "ElectrolyteKey",
    "PureWater",
    "Solution",
    "SolutionWithElectrolyte",
    "WATER_DENSITY",
    "WATER_MOLAR_MASS",
    "resolve_solution",
]
