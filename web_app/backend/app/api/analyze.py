"""
Эндпоинт ``POST /api/installations/analyze`` — анализ файла под установку.

В отличие от legacy-``POST /api/analyze`` (CO₂-solubility), этот эндпоинт
знает о профиле установки и возвращает ролевые графики (§5 ТЗ) плюс
``file_token``, по которому далее можно вызвать ``POST /api/transition`` без
повторной загрузки файла.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter
from fastapi import File
from fastapi import Form
from fastapi import HTTPException
from fastapi import UploadFile

from app.domain.channel import ChannelRole
from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.infrastructure.file_cache import FileCache
from app.infrastructure.file_cache import get_file_cache
from app.schemas.analysis import InstallationAnalysisRequest
from app.schemas.analysis import InstallationAnalysisResponse
from app.services.analysis_service import InstallationAnalysisService
from app.services.analysis_service import get_analysis_service
from app.services.parsing.excel_parser import ExcelParseError

router = APIRouter(prefix="/api/installations", tags=["installations"])

logger = logging.getLogger(__name__)


@router.post("/analyze", response_model=InstallationAnalysisResponse)
async def analyze_installation(
    file: UploadFile = File(...),
    request: str = Form(...),
) -> InstallationAnalysisResponse:
    """Разобрать файл под конкретную установку и вернуть ролевые графики.

    Args:
        file: Загруженный Excel-файл с данными эксперимента.
        request: JSON-строка с :class:`InstallationAnalysisRequest`
            (передаётся как form-поле, т.к. ``multipart/form-data``).

    Returns:
        :class:`InstallationAnalysisResponse` — графики §5, ``file_token``
        для последующего расчёта §7, синхронизированные timestamp-ы.

    Raises:
        HTTPException(400): Проблемы с файлом/установкой/парсингом.
        HTTPException(422): Невалидный JSON ``request``.
    """
    try:
        payload = InstallationAnalysisRequest.model_validate_json(request)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Некорректные параметры анализа: {exc}",
        ) from exc

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Файл пустой")

    try:
        column_overrides = _parse_column_overrides(payload.column_overrides)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache: FileCache = get_file_cache()
    original_name = file.filename or "dataset.xlsx"
    file_token = cache.put(
        content,
        original_name=original_name,
        installation_key=payload.installation,
        metadata={
            "time_column": payload.time_column or "",
            "column_overrides_json": json.dumps(payload.column_overrides, ensure_ascii=False),
        },
    )

    try:
        entry = cache.get(file_token)
        service: InstallationAnalysisService = get_analysis_service()

        result = service.analyze(
            installation_key=payload.installation,
            file_path=entry.path,
            column_overrides=column_overrides,
            time_column=payload.time_column,
        )
    except NotFoundError as exc:
        cache.forget(file_token)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        cache.forget(file_token)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExcelParseError as exc:
        cache.forget(file_token)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover — безопасная «стена»
        cache.forget(file_token)
        logger.exception("Непредвиденная ошибка анализа установки")
        raise HTTPException(status_code=500, detail=f"Ошибка анализа: {exc}") from exc

    logger.info(
        "Проанализирован файл %s под установку %s: %d строк, %d графиков",
        original_name,
        payload.installation,
        result.dataset.size,
        len(result.charts),
    )

    return InstallationAnalysisResponse(
        filename=original_name,
        installation_key=result.installation.key.value,
        installation_label=result.installation.label,
        file_token=file_token,
        timestamps_iso=list(result.dataset.timestamps_iso),
        hours=list(result.dataset.hours),
        row_count=result.dataset.size,
        charts=result.charts,
        metadata=dict(result.dataset.metadata),
        warnings=[],
    )


def _parse_column_overrides(
    raw: dict[str, str],
) -> dict[ChannelRole, str] | None:
    """Преобразовать строковые ключи переопределений в ``ChannelRole``.

    Args:
        raw: Словарь ``{"pressure": "Давление 1", ...}`` из payload.

    Returns:
        Словарь с enum-ключами или ``None``, если переопределений нет.

    Raises:
        ValidationError: Если встречен неизвестный ключ роли.
    """
    if not raw:
        return None
    parsed: dict[ChannelRole, str] = {}
    for key, value in raw.items():
        try:
            role = ChannelRole(key)
        except ValueError as exc:
            raise ValidationError(f"Неизвестная роль канала в column_overrides: '{key}'") from exc
        parsed[role] = value
    return parsed


__all__ = ["router"]
