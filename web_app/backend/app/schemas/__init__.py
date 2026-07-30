"""
Pydantic-схемы HTTP API.

Модуль — composition root для всех DTO. Ре-экспортирует классы из подмодулей,
чтобы внешний код мог писать ``from app.schemas import SetupPayload``, не
заботясь о конкретном файле-источнике.

Разбиение по файлам:

* :mod:`app.schemas.common` — общие утилитарные схемы (колонки файла, спеки
  графиков);
* :mod:`app.schemas.setup` — конфигурация эксперимента и настройки графиков;
* :mod:`app.schemas.reference` — справочники установок, газов, электролитов,
  промоутеров, методик;
* :mod:`app.schemas.analysis` — ответы эндпоинтов загрузки/анализа файла;
* :mod:`app.schemas.transition` — расчёт массопереноса §7.
"""

from .analysis import AnalysisResponse
from .analysis import FileInspectionResponse
from .analysis import InstallationAnalysisRequest
from .analysis import InstallationAnalysisResponse
from .common import ChartSpec
from .common import DataColumnSchema
from .reference import ChannelSpec
from .reference import ElectrolyteInfo
from .reference import GasComponentInfo
from .reference import GasInfo
from .reference import InstallationInfo
from .reference import MethodInfo
from .reference import PromoterInfo
from .reference import ReferenceResponse
from .setup import ExperimentConfigPayload
from .setup import PlotSettingsPayload
from .setup import SetupPayload
from .transition import MarkerPointPayload
from .transition import TransitionRequest
from .transition import TransitionResult

__all__ = [
    "AnalysisResponse",
    "ChannelSpec",
    "ChartSpec",
    "DataColumnSchema",
    "ElectrolyteInfo",
    "ExperimentConfigPayload",
    "FileInspectionResponse",
    "InstallationAnalysisRequest",
    "InstallationAnalysisResponse",
    "GasComponentInfo",
    "GasInfo",
    "InstallationInfo",
    "MarkerPointPayload",
    "MethodInfo",
    "PlotSettingsPayload",
    "PromoterInfo",
    "ReferenceResponse",
    "SetupPayload",
    "TransitionRequest",
    "TransitionResult",
]
