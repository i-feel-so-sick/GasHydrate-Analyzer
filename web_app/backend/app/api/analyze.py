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
from app.infrastructure.file_cache import FileCacheError
from app.infrastructure.file_cache import get_file_cache
from app.infrastructure.uploads import UploadTooLargeError
from app.infrastructure.uploads import UploadValidationError
from app.infrastructure.uploads import read_upload_limited
from app.infrastructure.uploads import safe_display_filename
from app.infrastructure.uploads import validated_upload_suffix
from app.schemas.analysis import InstallationAnalysisRequest
from app.schemas.analysis import InstallationAnalysisResponse
from app.services.analysis_service import InstallationAnalysisService
from app.services.analysis_service import get_analysis_service
from app.services.parsing.excel_parser import ExcelParseError
from app.services.parsing.table_reader import CSV_SUFFIXES
from app.services.parsing.table_reader import EXCEL_SUFFIXES
from app.services.transition_snapshot import TransitionSnapshot

router = APIRouter(prefix="/api/installations", tags=["installations"])

logger = logging.getLogger(__name__)


@router.post("/analyze", response_model=InstallationAnalysisResponse)
def analyze_installation(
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

    try:
        suffix = validated_upload_suffix(
            file.filename,
            supported_suffixes=EXCEL_SUFFIXES | CSV_SUFFIXES,
        )
        content = read_upload_limited(file)
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        column_overrides = _parse_column_overrides(payload.column_overrides)
        unit_overrides = _parse_unit_overrides(payload.unit_overrides)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    cache: FileCache = get_file_cache()
    original_name = safe_display_filename(file.filename, suffix)
    try:
        with cache.put_and_checkout(
            content,
            original_name=original_name,
            installation_key=payload.installation,
            metadata={
                "time_column": payload.time_column or "",
                "column_overrides_json": json.dumps(
                    payload.column_overrides,
                    ensure_ascii=False,
                ),
                "unit_overrides_json": json.dumps(
                    payload.unit_overrides,
                    ensure_ascii=False,
                ),
            },
        ) as (file_token, entry):
            service: InstallationAnalysisService = get_analysis_service()

            result = service.analyze(
                installation_key=payload.installation,
                file_path=entry.path,
                column_overrides=column_overrides,
                time_column=payload.time_column,
                unit_overrides=unit_overrides,
            )
            cache.set_transition_snapshot(
                file_token,
                TransitionSnapshot.from_dataset(result.dataset),
            )
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExcelParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileCacheError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
            headers={"Retry-After": "5"},
        ) from exc
    except Exception as exc:  # pragma: no cover — безопасная «стена»
        logger.exception("Непредвиденная ошибка анализа установки")
        raise HTTPException(status_code=500, detail="Внутренняя ошибка анализа") from exc

    logger.info(
        "Проанализирован файл %s под установку %s: %d строк, %d графиков",
        original_name,
        payload.installation,
        result.dataset.size,
        len(result.charts),
    )
    public_metadata = dict(result.dataset.metadata)
    public_metadata.pop("file_path", None)

    return InstallationAnalysisResponse(
        filename=original_name,
        installation_key=result.installation.key.value,
        installation_label=result.installation.label,
        file_token=file_token,
        timestamps_iso=list(result.dataset.timestamps_iso),
        hours=list(result.dataset.hours),
        row_count=result.dataset.size,
        charts=result.charts,
        metadata=public_metadata,
        warnings=list(result.warnings),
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
    return _parse_role_overrides(raw, field_name="column_overrides")


def _parse_unit_overrides(
    raw: dict[str, str],
) -> dict[ChannelRole, str] | None:
    """Преобразовать строковые ключи единиц измерения в ``ChannelRole``."""
    return _parse_role_overrides(raw, field_name="unit_overrides")


def _parse_role_overrides(
    raw: dict[str, str],
    *,
    field_name: str,
) -> dict[ChannelRole, str] | None:
    if not raw:
        return None
    parsed: dict[ChannelRole, str] = {}
    for key, value in raw.items():
        try:
            role = ChannelRole(key)
        except ValueError as exc:
            raise ValidationError(f"Неизвестная роль канала в {field_name}: '{key}'") from exc
        normalized = value.strip()
        if not normalized:
            raise ValidationError(f"Пустое значение для роли '{key}' в {field_name}")
        parsed[role] = normalized
    return parsed


__all__ = ["router"]
