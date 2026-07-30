"""
Методики проведения экспериментов.

Каждая установка поддерживает свой набор методик (ТЗ §6). Методика определяет,
какие дополнительные вычисления запускаются после загрузки данных и какие
поля показывает UI. На старте полностью реализована только «Измерение газа и
жидкости, перешедшего в гидрат» (методика массопереноса §7).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class MethodStatus(str, Enum):
    """Статус реализации методики.

    Заглушки («в разработке») видны в UI, но не запускают расчёт.
    """

    ACTIVE = "active"
    IN_DEVELOPMENT = "in_development"


class MethodKey(str, Enum):
    """Уникальный идентификатор методики в реестре."""

    FOOD_HYDRATE = "food_hydrate"
    GAS_LIQUID_TRANSITION = "gas_liquid_transition"
    DESALINATION = "desalination"
    DISSOCIATION_ENTHALPY = "dissociation_enthalpy"
    INCUBATOR = "incubator"


@dataclass(frozen=True)
class ExperimentMethod:
    """Описание методики проведения эксперимента.

    Attributes:
        key: Уникальный ключ методики.
        label: Человекочитаемая метка для UI.
        status: Статус реализации (активна / в разработке).
        description: Краткое описание задачи методики.
    """

    key: MethodKey
    label: str
    status: MethodStatus
    description: str = ""


METHOD_REGISTRY: dict[MethodKey, ExperimentMethod] = {
    MethodKey.FOOD_HYDRATE: ExperimentMethod(
        key=MethodKey.FOOD_HYDRATE,
        label="Получение пищевого гидрата",
        status=MethodStatus.IN_DEVELOPMENT,
    ),
    MethodKey.GAS_LIQUID_TRANSITION: ExperimentMethod(
        key=MethodKey.GAS_LIQUID_TRANSITION,
        label="Измерение газа и жидкости, перешедшего в гидрат",
        status=MethodStatus.ACTIVE,
        description="Расчёт K_g, K_s и массы гидрата по методике §7 ТЗ.",
    ),
    MethodKey.DESALINATION: ExperimentMethod(
        key=MethodKey.DESALINATION,
        label="Опреснение воды",
        status=MethodStatus.IN_DEVELOPMENT,
    ),
    MethodKey.DISSOCIATION_ENTHALPY: ExperimentMethod(
        key=MethodKey.DISSOCIATION_ENTHALPY,
        label="Измерение энтальпии диссоциации гидрата",
        status=MethodStatus.IN_DEVELOPMENT,
    ),
    MethodKey.INCUBATOR: ExperimentMethod(
        key=MethodKey.INCUBATOR,
        label="Инкубатор",
        status=MethodStatus.IN_DEVELOPMENT,
    ),
}
