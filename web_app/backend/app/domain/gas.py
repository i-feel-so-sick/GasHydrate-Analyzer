"""
Модели газов-гидратообразователей.

Реализованы два типа: чистый газ с фиксированной молярной массой и бинарная
смесь с расчётом молярной массы по правилу идеального смешения
(ТЗ §2). Иерархия открыта — для добавления, например, тройных смесей достаточно
объявить новый подкласс ``Gas``.
"""

from __future__ import annotations

import math
from abc import ABC
from abc import abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any

from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError


class HydrateStructure(str, Enum):
    """Структура газогидрата."""

    KS_I = "ks_i"
    KS_II = "ks_ii"


class GasKey(str, Enum):
    """Идентификаторы чистых газов и предопределённых бинарных смесей."""

    R134A = "r134a"
    R32 = "r32"
    CO2 = "co2"
    SF6 = "sf6"
    MIX_SF6_CO2 = "mix_sf6_co2"
    MIX_R134A_CO2 = "mix_r134a_co2"


class Gas(ABC):
    """Абстрактный газ-гидратообразователь.

    Интерфейс скрывает различия между чистыми газами и бинарными смесями.
    Клиенту нужна только молярная масса и идентификатор; остальное
    инкапсулировано в подклассах.
    """

    @property
    @abstractmethod
    def key(self) -> str:
        """Уникальный ключ газа для сериализации и поиска в реестре."""

    @property
    @abstractmethod
    def label(self) -> str:
        """Человекочитаемое название газа."""

    @property
    @abstractmethod
    def molar_mass(self) -> float:
        """Молярная масса газа, кг/моль.

        Для бинарных смесей возвращает $\\mu_{mix} = x_1\\mu_1 + x_2\\mu_2$.
        """

    @property
    @abstractmethod
    def is_mixture(self) -> bool:
        """Признак смеси (True для смесей, False для чистых газов)."""

    @property
    @abstractmethod
    def default_stoichiometric_number(self) -> float | None:
        """Справочное идеальное число гидратации ``N`` для расчёта §7.

        Для смесей возвращается эффективное значение по молярным долям, если
        оба компонента имеют справочное ``N``. Пользователь всё равно может
        переопределить значение в UI, потому что фактическое заполнение клеток
        зависит от условий эксперимента.
        """


@dataclass(frozen=True)
class PureGas(Gas):
    """Чистый газ-гидратообразователь с фиксированной молярной массой.

    Attributes:
        key_value: Уникальный ключ газа (``GasKey``), сериализуется как строка.
        label_value: Человекочитаемое название (например, «CO₂»).
        molar_mass_value: Молярная масса, кг/моль.
        hydrate_structure: Структура гидрата (КС-I / КС-II), справочно.
        default_stoichiometric_number_value: Идеальное число гидратации ``N``.
    """

    key_value: GasKey
    label_value: str
    molar_mass_value: float
    hydrate_structure: HydrateStructure | None = None
    default_stoichiometric_number_value: float | None = None

    def __post_init__(self) -> None:
        if not self.label_value.strip():
            raise ValidationError("Название газа не может быть пустым")
        if not math.isfinite(self.molar_mass_value) or self.molar_mass_value <= 0:
            raise ValidationError(
                "Молярная масса газа должна быть конечной и положительной, "
                f"получено {self.molar_mass_value}"
            )
        if self.default_stoichiometric_number_value is not None and (
            not math.isfinite(self.default_stoichiometric_number_value)
            or self.default_stoichiometric_number_value <= 0
        ):
            raise ValidationError(
                "Стехиометрическое число газа должно быть конечным и "
                f"положительным, получено {self.default_stoichiometric_number_value}"
            )

    @property
    def key(self) -> str:
        return self.key_value.value

    @property
    def label(self) -> str:
        return self.label_value

    @property
    def molar_mass(self) -> float:
        return self.molar_mass_value

    @property
    def is_mixture(self) -> bool:
        return False

    @property
    def default_stoichiometric_number(self) -> float | None:
        return self.default_stoichiometric_number_value


@dataclass(frozen=True)
class GasMixture(Gas):
    """Бинарная смесь газов.

    Молярная масса смеси рассчитывается по правилу идеального смешения
    (ТЗ §2):

    $$
    \\mu_{mix} = x_1 \\mu_1 + x_2 \\mu_2
    $$

    где $x_1 + x_2 = 1$ — молярные доли компонентов.

    Attributes:
        key_value: Уникальный ключ смеси.
        label_value: Человекочитаемое название (например, «SF₆ + CO₂»).
        component_a: Первый компонент смеси.
        component_b: Второй компонент смеси.
        fraction_a: Молярная доля первого компонента ($0 \\le x_1 \\le 1$).

    Raises:
        ValidationError: Если ``fraction_a`` вне диапазона [0, 1].
    """

    key_value: GasKey
    label_value: str
    component_a: PureGas
    component_b: PureGas
    fraction_a: float = 0.5

    def __post_init__(self) -> None:
        if not math.isfinite(self.fraction_a) or not 0.0 <= self.fraction_a <= 1.0:
            raise ValidationError(
                f"Молярная доля первого компонента должна быть в [0, 1], получено {self.fraction_a}"
            )
        if not self.label_value.strip():
            raise ValidationError("Название газовой смеси не может быть пустым")

    @property
    def key(self) -> str:
        return self.key_value.value

    @property
    def label(self) -> str:
        return self.label_value

    @property
    def fraction_b(self) -> float:
        """Молярная доля второго компонента ($x_2 = 1 - x_1$)."""
        return 1.0 - self.fraction_a

    @property
    def molar_mass(self) -> float:
        return (
            self.fraction_a * self.component_a.molar_mass
            + self.fraction_b * self.component_b.molar_mass
        )

    @property
    def is_mixture(self) -> bool:
        return True

    @property
    def default_stoichiometric_number(self) -> float | None:
        n_a = self.component_a.default_stoichiometric_number
        n_b = self.component_b.default_stoichiometric_number
        if n_a is None or n_b is None:
            return None
        return self.fraction_a * n_a + self.fraction_b * n_b

    def with_fraction(self, fraction_a: float) -> "GasMixture":
        """Вернуть новую смесь с изменённой долей первого компонента.

        Args:
            fraction_a: Новая молярная доля первого компонента, [0, 1].

        Returns:
            Новый экземпляр ``GasMixture`` с той же структурой компонентов.

        Raises:
            ValidationError: Если ``fraction_a`` вне диапазона [0, 1].
        """
        return GasMixture(
            key_value=self.key_value,
            label_value=self.label_value,
            component_a=self.component_a,
            component_b=self.component_b,
            fraction_a=fraction_a,
        )


# Константы молярных масс чистых газов (ТЗ §2), кг/моль.
_R134A = PureGas(
    key_value=GasKey.R134A,
    label_value="R134a (C₂H₂F₄)",
    molar_mass_value=0.10203,
    hydrate_structure=HydrateStructure.KS_II,
    default_stoichiometric_number_value=17.0,
)
_R32 = PureGas(
    key_value=GasKey.R32,
    label_value="R32 (CH₂F₂)",
    molar_mass_value=0.05202,
    hydrate_structure=HydrateStructure.KS_I,
    default_stoichiometric_number_value=5.75,
)
_CO2 = PureGas(
    key_value=GasKey.CO2,
    label_value="CO₂",
    molar_mass_value=0.04401,
    hydrate_structure=HydrateStructure.KS_I,
    default_stoichiometric_number_value=5.75,
)
_SF6 = PureGas(
    key_value=GasKey.SF6,
    label_value="SF₆",
    molar_mass_value=0.14605,
    hydrate_structure=HydrateStructure.KS_II,
    default_stoichiometric_number_value=17.0,
)


GAS_REGISTRY: dict[str, Gas] = {
    _R134A.key: _R134A,
    _R32.key: _R32,
    _CO2.key: _CO2,
    _SF6.key: _SF6,
    GasKey.MIX_SF6_CO2.value: GasMixture(
        key_value=GasKey.MIX_SF6_CO2,
        label_value="SF₆ + CO₂",
        component_a=_SF6,
        component_b=_CO2,
    ),
    GasKey.MIX_R134A_CO2.value: GasMixture(
        key_value=GasKey.MIX_R134A_CO2,
        label_value="R134a + CO₂",
        component_a=_R134A,
        component_b=_CO2,
    ),
}


def resolve_gas(key: str, *, fraction_a: float | None = None) -> Gas:
    """Получить экземпляр газа по ключу.

    Для смесей можно переопределить молярную долю первого компонента
    параметром ``fraction_a`` (новый экземпляр со значением из реестра в
    качестве шаблона).

    Args:
        key: Строковый ключ газа (см. ``GasKey``).
        fraction_a: Опциональная молярная доля первого компонента. Игнорируется
            для чистых газов. Для смесей: если не задана — используется
            значение по умолчанию из реестра.

    Returns:
        Экземпляр ``Gas`` (``PureGas`` или ``GasMixture``).

    Raises:
        NotFoundError: Если газ с таким ключом не зарегистрирован.
        ValidationError: Если для чистого газа передана ``fraction_a`` или для
            смеси — значение вне [0, 1].
    """
    gas = GAS_REGISTRY.get(key)
    if gas is None:
        raise NotFoundError(f"Газ с ключом '{key}' не зарегистрирован")
    if fraction_a is None:
        return gas
    if not gas.is_mixture:
        raise ValidationError(f"Для чистого газа '{key}' нельзя задавать молярную долю")
    assert isinstance(gas, GasMixture)
    return gas.with_fraction(fraction_a)


def serialize_gas(gas: Gas) -> dict[str, Any]:
    """Сериализовать газ в словарь для JSON-ответа.

    Args:
        gas: Экземпляр ``Gas``.

    Returns:
        Словарь с полями ``key``, ``label``, ``molar_mass``, ``is_mixture`` и
        (для смесей) описанием компонентов.
    """
    payload: dict[str, Any] = {
        "key": gas.key,
        "label": gas.label,
        "molar_mass": gas.molar_mass,
        "is_mixture": gas.is_mixture,
        "default_stoichiometric_number": gas.default_stoichiometric_number,
    }
    if isinstance(gas, PureGas) and gas.hydrate_structure is not None:
        payload["hydrate_structure"] = gas.hydrate_structure.value
    if isinstance(gas, GasMixture):
        payload["components"] = [
            {
                "key": gas.component_a.key,
                "label": gas.component_a.label,
                "molar_mass": gas.component_a.molar_mass,
                "hydrate_structure": (
                    gas.component_a.hydrate_structure.value
                    if gas.component_a.hydrate_structure is not None
                    else None
                ),
                "default_stoichiometric_number": (gas.component_a.default_stoichiometric_number),
            },
            {
                "key": gas.component_b.key,
                "label": gas.component_b.label,
                "molar_mass": gas.component_b.molar_mass,
                "hydrate_structure": (
                    gas.component_b.hydrate_structure.value
                    if gas.component_b.hydrate_structure is not None
                    else None
                ),
                "default_stoichiometric_number": (gas.component_b.default_stoichiometric_number),
            },
        ]
        payload["default_fraction_a"] = gas.fraction_a
    return payload


__all__ = [
    "GAS_REGISTRY",
    "Gas",
    "GasKey",
    "GasMixture",
    "HydrateStructure",
    "PureGas",
    "resolve_gas",
    "serialize_gas",
]
