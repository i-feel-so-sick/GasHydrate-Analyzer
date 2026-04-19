"""
Поверхностно-активные промоутеры гидратообразования.

На текущем этапе промоутер (SDS / Tryptophan) фигурирует в метаданных
эксперимента как метка — без влияния на формулы §7. Если в будущем появится
модель влияния промоутера на стехиометрическое число или плотность раствора,
её можно выразить через специализированный ``Solution`` без изменения API.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PromoterKey(str, Enum):
    """Ключи поддерживаемых промоутеров."""

    SDS = "sds"
    TRYPTOPHAN = "tryptophan"


@dataclass(frozen=True)
class Promoter:
    """Описание промоутера.

    Attributes:
        key: Уникальный идентификатор.
        label: Человекочитаемое название.
    """

    key: PromoterKey
    label: str


PROMOTER_REGISTRY: dict[PromoterKey, Promoter] = {
    PromoterKey.SDS: Promoter(key=PromoterKey.SDS, label="SDS"),
    PromoterKey.TRYPTOPHAN: Promoter(key=PromoterKey.TRYPTOPHAN, label="Tryptophan"),
}
