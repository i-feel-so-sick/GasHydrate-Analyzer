"""
Доменный слой приложения GasHydrate-Analyzer.

Содержит чистую бизнес-логику: модели установок, газов, растворов, промоутеров,
каналов измерений, а также расчёт массопереноса по методике §7 ТЗ.

Слой не зависит от FastAPI/Pandas и может использоваться в любой среде (CLI,
тесты, десктоп). Интеграция с конкретным транспортом выполняется в слое API.
"""

from .channel import Channel
from .channel import ChannelProfile
from .channel import ChannelRole
from .errors import DomainError
from .errors import ValidationError
from .gas import GAS_REGISTRY
from .gas import Gas
from .gas import GasMixture
from .gas import PureGas
from .gas import resolve_gas
from .installation import INSTALLATION_REGISTRY
from .installation import Autoclave
from .installation import Barrel
from .installation import Cube
from .installation import Installation
from .installation import OpticalCell
from .installation import SmallSetup
from .installation import resolve_installation
from .method import METHOD_REGISTRY
from .method import ExperimentMethod
from .method import MethodStatus
from .promoter import PROMOTER_REGISTRY
from .promoter import Promoter
from .solution import ELECTROLYTE_REGISTRY
from .solution import Electrolyte
from .solution import PureWater
from .solution import Solution
from .solution import SolutionWithElectrolyte
from .solution import resolve_solution
from .transition import TransitionInputs
from .transition import TransitionResult
from .transition import compute_transition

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
