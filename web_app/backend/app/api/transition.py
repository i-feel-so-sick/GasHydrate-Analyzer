"""
Эндпоинт ``POST /api/transition`` — расчёт массопереноса §7.

Клиент присылает ``file_token`` (из предыдущего ``POST /api/installations/analyze``),
конфигурацию эксперимента и две точки — начало и конец процесса
гидратообразования. Сервер подтягивает давление и температуру из файла в
выбранных строках и вызывает чистую :func:`compute_transition`.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi import HTTPException

from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.infrastructure.file_cache import FileCache
from app.infrastructure.file_cache import FileCacheError
from app.infrastructure.file_cache import get_file_cache
from app.schemas.transition import TransitionRequest
from app.schemas.transition import TransitionResult
from app.services.parsing.excel_parser import ExcelParseError
from app.services.transition_service import TransitionService
from app.services.transition_service import get_transition_service

router = APIRouter(prefix="/api", tags=["transition"])

logger = logging.getLogger(__name__)


@router.post("/transition", response_model=TransitionResult)
def compute_transition_endpoint(request: TransitionRequest) -> TransitionResult:
    """Посчитать массоперенос §7 по ранее загруженному файлу.

    Args:
        request: DTO c ``file_token``, конфигурацией эксперимента и двумя
            маркерами.

    Returns:
        :class:`TransitionResult` — полный набор промежуточных величин
        (§7.3–§7.16) плюс итоговые $K_g$, $K_s$.

    Raises:
        HTTPException(404): Неизвестный ``file_token`` или ключ установки/газа.
        HTTPException(400): Нарушены инварианты расчёта или парсинга файла.
    """
    cache: FileCache = get_file_cache()

    service: TransitionService = get_transition_service()

    try:
        with cache.checkout(request.file_token) as entry:
            return service.compute(
                request=request,
                file_path=entry.path,
                file_metadata=entry.metadata,
                expected_installation_key=entry.installation_key,
                snapshot=entry.transition_snapshot,
            )
    except FileCacheError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExcelParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        logger.exception("Непредвиденная ошибка расчёта §7")
        raise HTTPException(status_code=500, detail="Внутренняя ошибка расчёта §7") from exc


__all__ = ["router"]
