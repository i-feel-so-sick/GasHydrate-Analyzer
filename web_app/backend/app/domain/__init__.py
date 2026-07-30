"""
Доменный слой приложения GasHydrate-Analyzer.

Содержит чистую бизнес-логику: модели установок, газов, растворов, промоутеров,
каналов измерений, а также расчёт массопереноса по методике §7 ТЗ.

Слой не зависит от FastAPI/Pandas и может использоваться в любой среде (CLI,
тесты, десктоп). Интеграция с конкретным транспортом выполняется в слое API.
"""

from app.domain.channel import Channel
from app.domain.channel import ChannelProfile
from app.domain.channel import ChannelRole
from app.domain.errors import DomainError
from app.domain.errors import ValidationError
from app.domain.gas import GAS_REGISTRY
from app.domain.gas import Gas
from app.domain.gas import GasMixture
from app.domain.gas import PureGas
from app.domain.gas import resolve_gas
from app.domain.installation import INSTALLATION_REGISTRY
from app.domain.installation import Autoclave
from app.domain.installation import Barrel
from app.domain.installation import Cube
from app.domain.installation import Installation
from app.domain.installation import OpticalCell
from app.domain.installation import SmallSetup
from app.domain.installation import resolve_installation
from app.domain.method import METHOD_REGISTRY
from app.domain.method import ExperimentMethod
from app.domain.method import MethodStatus
from app.domain.promoter import PROMOTER_REGISTRY
from app.domain.promoter import Promoter
from app.domain.solution import ELECTROLYTE_REGISTRY
from app.domain.solution import Electrolyte
from app.domain.solution import PureWater
from app.domain.solution import Solution
from app.domain.solution import SolutionWithElectrolyte
from app.domain.solution import resolve_solution
from app.domain.transition import TransitionInputs
from app.domain.transition import TransitionResult
from app.domain.transition import compute_transition

__all__ = [
    "Autoclave",
    "Barrel",
    "Channel",
    "ChannelProfile",
    "ChannelRole",
    "Cube",
    "DomainError",
    "ELECTROLYTE_REGISTRY",
    "Electrolyte",
    "ExperimentMethod",
    "GAS_REGISTRY",
    "Gas",
    "GasMixture",
    "INSTALLATION_REGISTRY",
    "Installation",
    "METHOD_REGISTRY",
    "MethodStatus",
    "OpticalCell",
    "PROMOTER_REGISTRY",
    "Promoter",
    "PureGas",
    "PureWater",
    "SmallSetup",
    "Solution",
    "SolutionWithElectrolyte",
    "TransitionInputs",
    "TransitionResult",
    "ValidationError",
    "compute_transition",
    "resolve_gas",
    "resolve_installation",
    "resolve_solution",
]
