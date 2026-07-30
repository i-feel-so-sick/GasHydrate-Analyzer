"""
DTO для эндпоинта ``GET /api/reference``.

Справочник включает установки (с каналами и методиками), газы, электролиты,
промоутеры. Клиент загружает его один раз при старте и использует для
построения каскадных дропдаунов.
"""

from __future__ import annotations

from pydantic import BaseModel
from pydantic import Field


class ChannelSpec(BaseModel):
    """Описание одного канала установки."""

    role: str
    label: str
    default_column: str
    default_unit: str
    required: bool


class MethodInfo(BaseModel):
    """Методика эксперимента (ТЗ §6)."""

    key: str
    label: str
    status: str
    description: str = ""


class InstallationInfo(BaseModel):
    """Установка (ТЗ §1) с каналами и методиками."""

    key: str
    label: str
    default_volume_m3: float
    channels: list[ChannelSpec]
    methods: list[MethodInfo]


class GasComponentInfo(BaseModel):
    """Компонент бинарной смеси."""

    key: str
    label: str
    molar_mass: float
    hydrate_structure: str | None = None
    default_stoichiometric_number: float | None = None


class GasInfo(BaseModel):
    """Газ или бинарная смесь (ТЗ §2)."""

    key: str
    label: str
    molar_mass: float
    is_mixture: bool
    hydrate_structure: str | None = None
    default_stoichiometric_number: float | None = None
    components: list[GasComponentInfo] = Field(default_factory=list)
    default_fraction_a: float | None = None


class ElectrolyteInfo(BaseModel):
    """Электролит с фиксированной плотностью (ТЗ §4)."""

    key: str
    label: str
    density_kg_m3: float
    molar_mass_kg_mol: float


class PromoterInfo(BaseModel):
    """Промоутер (ТЗ §3)."""

    key: str
    label: str


class ReferenceResponse(BaseModel):
    """Полный справочник для клиента."""

    installations: list[InstallationInfo]
    gases: list[GasInfo]
    electrolytes: list[ElectrolyteInfo]
    promoters: list[PromoterInfo]
    water_density_kg_m3: float
