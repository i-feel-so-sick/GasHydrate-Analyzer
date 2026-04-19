"""
Модель измерительных каналов установки.

Канал — логический источник данных: давление, температура газа, температура
жидкости и т.п. Каждый канал связан с колонкой в исходном файле; связь
представлена структурой ``Channel``.

Профиль каналов (``ChannelProfile``) описывает ожидаемый набор каналов для
конкретной установки и используется парсером для валидации файлов и
чарт-билдерами — для выбора, что и на каком графике рисовать.
"""

from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field
from enum import Enum
from typing import Iterable


class ChannelRole(str, Enum):
    """Логическая роль канала измерения.

    Значения сериализуются как строки, что позволяет напрямую использовать их
    в Pydantic-схемах и JSON-ответах API.
    """

    PRESSURE = "pressure"
    GAS_TEMPERATURE = "gas_temperature"
    LIQUID_TEMPERATURE = "liquid_temperature"
    BOX_TEMPERATURE = "box_temperature"
    ROOM_TEMPERATURE = "room_temperature"
    TEMPERATURE_1 = "temperature_1"
    TEMPERATURE_2 = "temperature_2"
    TEMPERATURE_3 = "temperature_3"
    TEMPERATURE_4 = "temperature_4"
    TEMPERATURE_5 = "temperature_5"
    TEMPERATURE_6 = "temperature_6"


# Человекочитаемые метки ролей для UI. Порядок не важен, ключи должны покрывать
# все значения ChannelRole.
ROLE_LABELS: dict[ChannelRole, str] = {
    ChannelRole.PRESSURE: "Давление",
    ChannelRole.GAS_TEMPERATURE: "Температура газа",
    ChannelRole.LIQUID_TEMPERATURE: "Температура жидкости",
    ChannelRole.BOX_TEMPERATURE: "Температура короба",
    ChannelRole.ROOM_TEMPERATURE: "Температура комнаты",
    ChannelRole.TEMPERATURE_1: "Температура 1",
    ChannelRole.TEMPERATURE_2: "Температура 2",
    ChannelRole.TEMPERATURE_3: "Температура 3",
    ChannelRole.TEMPERATURE_4: "Температура 4",
    ChannelRole.TEMPERATURE_5: "Температура 5",
    ChannelRole.TEMPERATURE_6: "Температура 6",
}


@dataclass(frozen=True)
class Channel:
    """Описание одного измерительного канала в профиле установки.

    Attributes:
        role: Логическая роль канала (давление, температура газа и т.п.).
        default_column: Имя колонки в файле по умолчанию. Пользователь может
            переопределить маппинг через UI.
        default_unit: Единица измерения по умолчанию для отображения.
        required: Является ли канал обязательным для данной установки.
            Если True, отсутствие колонки приводит к ошибке парсинга.
    """

    role: ChannelRole
    default_column: str
    default_unit: str
    required: bool = True

    @property
    def label(self) -> str:
        """Человекочитаемая метка канала для UI."""
        return ROLE_LABELS[self.role]


@dataclass(frozen=True)
class ChannelProfile:
    """Набор каналов, ожидаемых для конкретной установки.

    Профиль задаёт порядок каналов для построения графиков и позволяет
    находить канал по роли.

    Attributes:
        channels: Упорядоченный список каналов установки.
    """

    channels: tuple[Channel, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        seen: set[ChannelRole] = set()
        for channel in self.channels:
            if channel.role in seen:
                raise ValueError(f"Дубликат роли канала в профиле: {channel.role.value}")
            seen.add(channel.role)

    def by_role(self, role: ChannelRole) -> Channel | None:
        """Найти канал по логической роли.

        Args:
            role: Искомая роль канала.

        Returns:
            Канал, если он присутствует в профиле, иначе ``None``.
        """
        for channel in self.channels:
            if channel.role == role:
                return channel
        return None

    def roles(self) -> tuple[ChannelRole, ...]:
        """Упорядоченный кортеж ролей каналов профиля."""
        return tuple(channel.role for channel in self.channels)

    @classmethod
    def from_iterable(cls, channels: Iterable[Channel]) -> "ChannelProfile":
        """Сконструировать профиль из итерируемого набора каналов.

        Args:
            channels: Последовательность каналов.

        Returns:
            Новый экземпляр ``ChannelProfile``.
        """
        return cls(channels=tuple(channels))
