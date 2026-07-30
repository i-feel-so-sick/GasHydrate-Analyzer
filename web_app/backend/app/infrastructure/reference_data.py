"""
Адаптер: доменные реестры → ``ReferenceResponse`` DTO.

Вынесен отдельным модулем, чтобы:

* домен не знал о Pydantic (чистая доменная модель);
* API-слой не занимался сериализацией ручками;
* сборку справочника можно было переиспользовать в интеграционных тестах.
"""

from __future__ import annotations

from app.domain.channel import Channel
from app.domain.gas import GAS_REGISTRY
from app.domain.gas import Gas
from app.domain.gas import GasMixture
from app.domain.gas import PureGas
from app.domain.installation import INSTALLATION_REGISTRY
from app.domain.installation import Installation
from app.domain.promoter import PROMOTER_REGISTRY
from app.domain.solution import ELECTROLYTE_REGISTRY
from app.domain.solution import WATER_DENSITY
from app.schemas.reference import ChannelSpec
from app.schemas.reference import ElectrolyteInfo
from app.schemas.reference import GasComponentInfo
from app.schemas.reference import GasInfo
from app.schemas.reference import InstallationInfo
from app.schemas.reference import MethodInfo
from app.schemas.reference import PromoterInfo
from app.schemas.reference import ReferenceResponse


def build_reference_response() -> ReferenceResponse:
    """Собрать ответ ``/api/reference`` из доменных реестров.

    Returns:
        Экземпляр :class:`ReferenceResponse` с полной таблицей установок,
        газов, электролитов и промоутеров.
    """
    return ReferenceResponse(
        installations=[
            _installation_to_info(installation_cls())
            for installation_cls in INSTALLATION_REGISTRY.values()
        ],
        gases=[_gas_to_info(gas) for gas in GAS_REGISTRY.values()],
        electrolytes=[
            ElectrolyteInfo(
                key=electrolyte.key.value,
                label=electrolyte.label,
                density_kg_m3=electrolyte.density_kg_m3,
                molar_mass_kg_mol=electrolyte.molar_mass_kg_mol,
            )
            for electrolyte in ELECTROLYTE_REGISTRY.values()
        ],
        promoters=[
            PromoterInfo(key=promoter.key.value, label=promoter.label)
            for promoter in PROMOTER_REGISTRY.values()
        ],
        water_density_kg_m3=WATER_DENSITY,
    )


def _installation_to_info(installation: Installation) -> InstallationInfo:
    """Преобразовать установку в DTO."""
    return InstallationInfo(
        key=installation.key.value,
        label=installation.label,
        default_volume_m3=installation.default_volume_m3,
        channels=[_channel_to_spec(channel) for channel in installation.channel_profile().channels],
        methods=[
            MethodInfo(
                key=method.key.value,
                label=method.label,
                status=method.status.value,
                description=method.description,
            )
            for method in installation.available_methods()
        ],
    )


def _channel_to_spec(channel: Channel) -> ChannelSpec:
    """Преобразовать канал в DTO."""
    return ChannelSpec(
        role=channel.role.value,
        label=channel.label,
        default_column=channel.default_column,
        default_unit=channel.default_unit,
        required=channel.required,
    )


def _gas_to_info(gas: Gas) -> GasInfo:
    """Преобразовать газ в DTO."""
    info = GasInfo(
        key=gas.key,
        label=gas.label,
        molar_mass=gas.molar_mass,
        is_mixture=gas.is_mixture,
        default_stoichiometric_number=gas.default_stoichiometric_number,
    )
    if isinstance(gas, PureGas) and gas.hydrate_structure is not None:
        info.hydrate_structure = gas.hydrate_structure.value
    if isinstance(gas, GasMixture):
        info.components = [
            GasComponentInfo(
                key=gas.component_a.key,
                label=gas.component_a.label,
                molar_mass=gas.component_a.molar_mass,
                hydrate_structure=(
                    gas.component_a.hydrate_structure.value
                    if gas.component_a.hydrate_structure is not None
                    else None
                ),
                default_stoichiometric_number=gas.component_a.default_stoichiometric_number,
            ),
            GasComponentInfo(
                key=gas.component_b.key,
                label=gas.component_b.label,
                molar_mass=gas.component_b.molar_mass,
                hydrate_structure=(
                    gas.component_b.hydrate_structure.value
                    if gas.component_b.hydrate_structure is not None
                    else None
                ),
                default_stoichiometric_number=gas.component_b.default_stoichiometric_number,
            ),
        ]
        info.default_fraction_a = gas.fraction_a
    return info
