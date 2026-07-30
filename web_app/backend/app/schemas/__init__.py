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

from app.schemas.analysis import AnalysisResponse
from app.schemas.analysis import FileInspectionResponse
from app.schemas.analysis import InstallationAnalysisRequest
from app.schemas.analysis import InstallationAnalysisResponse
from app.schemas.common import ChartSpec
from app.schemas.common import DataColumnSchema
from app.schemas.reference import ChannelSpec
from app.schemas.reference import ElectrolyteInfo
from app.schemas.reference import GasComponentInfo
from app.schemas.reference import GasInfo
from app.schemas.reference import InstallationInfo
from app.schemas.reference import MethodInfo
from app.schemas.reference import PromoterInfo
from app.schemas.reference import ReferenceResponse
from app.schemas.setup import ExperimentConfigPayload
from app.schemas.setup import PlotSettingsPayload
from app.schemas.setup import SetupPayload
from app.schemas.transition import MarkerPointPayload
from app.schemas.transition import TransitionRequest
from app.schemas.transition import TransitionResult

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
