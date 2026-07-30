"""
Модели лабораторных газогидратных установок.

Каждая установка (ТЗ §1) описывается подклассом ``Installation`` и задаёт:

* ключ и отображаемое название;
* объём реактора по умолчанию ($V_{reactor}$, редактируется пользователем в UI);
* профиль измерительных каналов (для парсера и чарт-билдера);
* список поддерживаемых методик (ТЗ §6).

Добавление новой установки сводится к объявлению нового подкласса и его
регистрации в :data:`INSTALLATION_REGISTRY`. API-слой на это никак не реагирует.
"""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from enum import Enum
from typing import ClassVar

from app.domain.channel import Channel
from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole
from app.domain.errors import NotFoundError
from app.domain.method import METHOD_REGISTRY
from app.domain.method import ExperimentMethod
from app.domain.method import MethodKey


class InstallationKey(str, Enum):
    """Идентификаторы установок."""

    AUTOCLAVE = "autoclave"
    OPTICAL_CELL = "optical_cell"
    CUBE = "cube"
    SMALL_SETUP = "small_setup"
    BARREL = "barrel"


class Installation(ABC):
    """Абстрактная лабораторная установка.

    Подклассы должны задать ``key``, ``label``, ``default_volume_m3`` и
    реализовать ``channel_profile``/``method_keys``. Объём реактора по
    умолчанию равен ``0.0`` — это сознательная заглушка: утверждённых значений
    ещё нет, пользователь всегда задаёт $V_{reactor}$ в UI.
    """

    key: ClassVar[InstallationKey]
    label: ClassVar[str]
    default_volume_m3: ClassVar[float] = 0.0

    @abstractmethod
    def channel_profile(self) -> ChannelProfile:
        """Ожидаемый набор измерительных каналов установки."""

    @abstractmethod
    def method_keys(self) -> tuple[MethodKey, ...]:
        """Ключи методик, применимых к данной установке."""

    def available_methods(self) -> tuple[ExperimentMethod, ...]:
        """Список методик с их актуальным статусом реализации.

        Returns:
            Кортеж ``ExperimentMethod`` в порядке, заданном ``method_keys``.
        """
        return tuple(METHOD_REGISTRY[key] for key in self.method_keys())


class Autoclave(Installation):
    """Установка «Автоклав» (ТЗ §5.1)."""

    key = InstallationKey.AUTOCLAVE
    label = "Автоклав"
    default_volume_m3 = 0.0

    def channel_profile(self) -> ChannelProfile:
        return ChannelProfile.from_iterable(
            [
                Channel(
                    role=ChannelRole.PRESSURE,
                    default_column="Давление",
                    default_unit="0.1 бар",
                ),
                Channel(
                    role=ChannelRole.GAS_TEMPERATURE,
                    default_column="ТемператураГаза",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.LIQUID_TEMPERATURE,
                    default_column="ТемператураЖидкости",
                    default_unit="°C",
                ),
            ]
        )

    def method_keys(self) -> tuple[MethodKey, ...]:
        return (MethodKey.FOOD_HYDRATE, MethodKey.GAS_LIQUID_TRANSITION)


class OpticalCell(Installation):
    """Установка «Смотровое окно» (ТЗ §5.2): давление + 6 термопар."""

    key = InstallationKey.OPTICAL_CELL
    label = "Смотровое окно"
    default_volume_m3 = 0.0

    def channel_profile(self) -> ChannelProfile:
        roles = (
            ChannelRole.TEMPERATURE_1,
            ChannelRole.TEMPERATURE_2,
            ChannelRole.TEMPERATURE_3,
            ChannelRole.TEMPERATURE_4,
            ChannelRole.TEMPERATURE_5,
            ChannelRole.TEMPERATURE_6,
        )
        channels = [
            Channel(
                role=ChannelRole.PRESSURE,
                default_column="Давление",
                default_unit="0.1 бар",
            )
        ]
        for i, role in enumerate(roles, start=1):
            channels.append(
                Channel(
                    role=role,
                    default_column=f"Температура{i}",
                    default_unit="°C",
                )
            )
        return ChannelProfile.from_iterable(channels)

    def method_keys(self) -> tuple[MethodKey, ...]:
        return (MethodKey.DESALINATION, MethodKey.GAS_LIQUID_TRANSITION)


class Cube(Installation):
    """Установка «Кубик» (ТЗ §5.3 — в разработке).

    Профиль каналов пока пуст, доступных методик нет. Заглушка нужна, чтобы
    UI мог показать установку в списке со статусом «в разработке».
    """

    key = InstallationKey.CUBE
    label = "Кубик"
    default_volume_m3 = 0.0

    def channel_profile(self) -> ChannelProfile:
        return ChannelProfile.from_iterable([])

    def method_keys(self) -> tuple[MethodKey, ...]:
        return ()


class SmallSetup(Installation):
    """Установка «Малая установка» (ТЗ §5.4)."""

    key = InstallationKey.SMALL_SETUP
    label = "Малая установка"
    default_volume_m3 = 0.0

    def channel_profile(self) -> ChannelProfile:
        return ChannelProfile.from_iterable(
            [
                Channel(
                    role=ChannelRole.PRESSURE,
                    default_column="Давление",
                    default_unit="0.1 бар",
                ),
                Channel(
                    role=ChannelRole.GAS_TEMPERATURE,
                    default_column="ТемператураГаза",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.LIQUID_TEMPERATURE,
                    default_column="ТемператураЖидкости",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.BOX_TEMPERATURE,
                    default_column="ТемператураВКоробе",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.ROOM_TEMPERATURE,
                    default_column="ТемператураВКомнате",
                    default_unit="°C",
                ),
            ]
        )

    def method_keys(self) -> tuple[MethodKey, ...]:
        return (
            MethodKey.GAS_LIQUID_TRANSITION,
            MethodKey.DISSOCIATION_ENTHALPY,
        )


class Barrel(Installation):
    """Установка «Бочка» (ТЗ §5.5)."""

    key = InstallationKey.BARREL
    label = "Бочка"
    default_volume_m3 = 0.0

    def channel_profile(self) -> ChannelProfile:
        return ChannelProfile.from_iterable(
            [
                Channel(
                    role=ChannelRole.PRESSURE,
                    default_column="Давление",
                    default_unit="0.1 бар",
                ),
                Channel(
                    role=ChannelRole.GAS_TEMPERATURE,
                    default_column="ТемператураГаза",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.LIQUID_TEMPERATURE,
                    default_column="ТемператураЖидкости",
                    default_unit="°C",
                ),
                Channel(
                    role=ChannelRole.ROOM_TEMPERATURE,
                    default_column="ТемператураВКомнате",
                    default_unit="°C",
                ),
            ]
        )

    def method_keys(self) -> tuple[MethodKey, ...]:
        return (MethodKey.GAS_LIQUID_TRANSITION, MethodKey.INCUBATOR)


INSTALLATION_REGISTRY: dict[InstallationKey, type[Installation]] = {
    Autoclave.key: Autoclave,
    OpticalCell.key: OpticalCell,
    Cube.key: Cube,
    SmallSetup.key: SmallSetup,
    Barrel.key: Barrel,
}


def resolve_installation(key: str) -> Installation:
    """Получить экземпляр установки по ключу.

    Args:
        key: Строковый ключ установки (значение ``InstallationKey``).

    Returns:
        Экземпляр соответствующего подкласса ``Installation``.

    Raises:
        NotFoundError: Если установка с таким ключом не зарегистрирована.
    """
    try:
        key_enum = InstallationKey(key)
    except ValueError as exc:
        raise NotFoundError(f"Установка с ключом '{key}' не зарегистрирована") from exc
    return INSTALLATION_REGISTRY[key_enum]()


__all__ = [
    "Autoclave",
    "Barrel",
    "Cube",
    "INSTALLATION_REGISTRY",
    "Installation",
    "InstallationKey",
    "OpticalCell",
    "SmallSetup",
    "resolve_installation",
]
