"""
Эндпоинт ``GET /api/reference`` — справочник установок, газов, электролитов
и промоутеров (ТЗ §1–§4).

Клиент загружает справочник один раз при старте и использует для построения
каскадных дропдаунов настройки эксперимента.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.infrastructure.reference_data import build_reference_response
from app.schemas.reference import ReferenceResponse

router = APIRouter(prefix="/api", tags=["reference"])


@router.get("/reference", response_model=ReferenceResponse)
def get_reference() -> ReferenceResponse:
    """Вернуть полный справочник для UI.

    Returns:
        :class:`ReferenceResponse` — установки (с каналами и методиками),
        газы (включая бинарные смеси), электролиты, промоутеры, плотность
        воды для справочного отображения.
    """
    return build_reference_response()
