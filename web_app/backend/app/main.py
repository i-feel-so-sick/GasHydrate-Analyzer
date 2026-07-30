from __future__ import annotations

import logging
import math
import os
from decimal import Decimal
from numbers import Complex
from numbers import Real
from typing import Any
from typing import Dict
from typing import List

import pandas as pd
from fastapi import FastAPI
from fastapi import File
from fastapi import Form
from fastapi import HTTPException
from fastapi import UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.api.analyze import router as installations_router
from app.api.reference import router as reference_router
from app.api.transition import router as transition_router
from app.domain.legacy_data import DEFAULT_TIME_COLUMN
from app.domain.legacy_data import get_default_data_columns
from app.domain.legacy_data import normalize_data_columns
from app.domain.legacy_data import normalize_time_column
from app.infrastructure.uploads import UploadTooLargeError
from app.infrastructure.uploads import UploadValidationError
from app.infrastructure.uploads import safe_display_filename
from app.infrastructure.uploads import validated_upload_suffix
from app.infrastructure.uploads import write_upload_to_temp
from app.plot_builders import build_data_charts
from app.plot_builders import build_setup
from app.plot_builders import build_solubility_charts
from app.plot_builders import convert_pressure_for_display
from app.plot_builders import limit_data_points
from app.plot_builders import preview_rows
from app.plot_builders import result_summary
from app.schemas import AnalysisResponse
from app.schemas import DataColumnSchema
from app.schemas import FileInspectionResponse
from app.schemas import PlotSettingsPayload
from app.schemas import SetupPayload
from app.services.parsing.legacy_parser import ExcelParser
from app.services.parsing.legacy_parser import ExcelParserError
from app.services.parsing.table_reader import CSV_SUFFIXES
from app.services.parsing.table_reader import EXCEL_SUFFIXES
from app.services.parsing.table_reader import read_tabular_file
from app.services.solubility_engine import analyze_solubility

logger = logging.getLogger(__name__)

MAX_LEGACY_CHART_POINTS_PER_SERIES = 10_000
MAX_LEGACY_TOTAL_CHART_POINTS = 100_000
DEFAULT_CORS_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


def _configured_cors_origins() -> list[str]:
    raw_origins = os.getenv("CORS_ORIGINS")
    if raw_origins is None:
        return list(DEFAULT_CORS_ORIGINS)
    configured = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    return configured or list(DEFAULT_CORS_ORIGINS)


app = FastAPI(title="GasHydrate-Analyzer Web API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(reference_router)
app.include_router(installations_router)
app.include_router(transition_router)


@app.get("/api/health")
def healthcheck() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/defaults")
def defaults() -> Dict[str, Any]:
    return {
        "time_column": DEFAULT_TIME_COLUMN,
        "data_columns": get_default_data_columns(),
        "plot_settings": PlotSettingsPayload().model_dump(),
        "setup": SetupPayload(
            time_column=DEFAULT_TIME_COLUMN,
            data_columns=[DataColumnSchema(**item) for item in get_default_data_columns()],
        ).model_dump(),
    }


@app.post("/api/files/inspect", response_model=FileInspectionResponse)
def inspect_file(file: UploadFile = File(...)) -> FileInspectionResponse:
    try:
        suffix = validated_upload_suffix(
            file.filename,
            supported_suffixes=EXCEL_SUFFIXES | CSV_SUFFIXES,
        )
        display_filename = safe_display_filename(file.filename, suffix)
        temp_path = write_upload_to_temp(file, suffix)
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        source_columns = ExcelParser.read_source_columns(temp_path)
        dataframe = ExcelParser.normalize_columns(
            read_tabular_file(temp_path, nrows=8),
            source_columns=source_columns,
        )
        columns = [str(column) for column in dataframe.columns]
        preview = _sanitize_preview(dataframe.head(8).to_dict(orient="records"))
        suggested_time = _suggest_time_column(columns)
        suggested_columns = _suggest_data_columns(dataframe, suggested_time)
        return FileInspectionResponse(
            filename=display_filename,
            columns=columns,
            preview_rows=preview,
            suggested_time_column=suggested_time,
            suggested_data_columns=suggested_columns,
        )
    except ExcelParserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Непредвиденная ошибка инспекции файла")
        raise HTTPException(status_code=400, detail="Не удалось прочитать файл") from exc
    finally:
        temp_path.unlink(missing_ok=True)


@app.post("/api/analyze", response_model=AnalysisResponse)
def analyze_file(
    file: UploadFile = File(...),
    setup: str = Form(...),
    plot_settings: str = Form(...),
) -> AnalysisResponse:
    try:
        setup_payload = SetupPayload.model_validate_json(setup)
        plot_settings_payload = PlotSettingsPayload.model_validate_json(plot_settings)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Некорректные параметры: {exc}") from exc

    try:
        suffix = validated_upload_suffix(
            file.filename,
            supported_suffixes=EXCEL_SUFFIXES | CSV_SUFFIXES,
        )
        display_filename = safe_display_filename(file.filename, suffix)
        temp_path = write_upload_to_temp(file, suffix)
    except UploadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    warnings: List[str] = []

    try:
        setup_obj = build_setup(setup_payload)
        experimental_data = ExcelParser.parse_file(
            temp_path,
            time_column=normalize_time_column(setup_obj.time_column),
            data_columns=normalize_data_columns(setup_obj.data_columns),
        )
        duplicate_time_rows_skipped = experimental_data.metadata.get(
            "duplicate_time_rows_skipped", "0"
        )
        if duplicate_time_rows_skipped not in {"", "0"}:
            warnings.append(
                "Пропущены строки с повторяющимися временными метками: "
                f"{duplicate_time_rows_skipped}. Для каждой метки оставлена первая строка."
            )

        normalized_data = convert_pressure_for_display(
            experimental_data, setup_obj, plot_settings_payload
        )
        series_count = max(1, len(normalized_data.series))
        extrema_budget = 2 + 2 * series_count
        chart_point_limit = min(
            MAX_LEGACY_CHART_POINTS_PER_SERIES,
            max(extrema_budget, MAX_LEGACY_TOTAL_CHART_POINTS // series_count),
        )
        requested_factor = plot_settings_payload.signal_downsample_factor
        requested_point_limit = normalized_data.size
        if requested_factor > 1:
            requested_point_limit = max(
                extrema_budget,
                (normalized_data.size + requested_factor - 1) // requested_factor,
            )
        final_point_limit = min(requested_point_limit, chart_point_limit)
        displayed_data = limit_data_points(normalized_data, final_point_limit)
        if chart_point_limit < requested_point_limit and normalized_data.size > chart_point_limit:
            warnings.append(
                "Для защиты интерфейса графики автоматически ограничены до "
                f"{displayed_data.size} точек на сигнал "
                f"(исходно {normalized_data.size}). Локальные минимумы и максимумы сохранены."
            )

        vessel_volume_m3 = float(setup_payload.vessel_volume_ml) / 1_000_000.0
        water_volume_m3 = float(setup_payload.water_volume_ml) / 1_000_000.0
        water_mass_kg = water_volume_m3 * 1000.0

        metadata = experimental_data.metadata.copy()
        # The parser works on a private temporary path; exposing it in the
        # response leaks server filesystem details and is not useful to UI.
        metadata.pop("file_path", None)
        metadata["displayed_rows"] = str(displayed_data.size)
        solubility_charts = []
        try:
            solubility_result = analyze_solubility(
                normalized_data,
                V_total=vessel_volume_m3,
                V_water=water_volume_m3,
                m_water=water_mass_kg,
            )
        except ValueError as exc:
            logger.info("Расчёт растворимости пропущен: %s", exc)
            warnings.append(f"Расчёт растворимости CO₂ пропущен: {exc}")
        else:
            metadata.update(result_summary(solubility_result))
            solubility_charts = build_solubility_charts(solubility_result)
        if requested_factor > 1:
            warnings.append(
                f"Запрошено прореживание x{requested_factor}; для отображения "
                f"оставлено {displayed_data.size} из {normalized_data.size} точек "
                "с сохранением локальных экстремумов."
            )

        return AnalysisResponse(
            filename=display_filename,
            metadata=metadata,
            columns=displayed_data.get_column_names(),
            units=displayed_data.units,
            row_count=experimental_data.size,
            time_range={
                "start": float(displayed_data.hours[0]),
                "end": float(displayed_data.hours[-1]),
            },
            setup=setup_payload,
            plot_settings=plot_settings_payload,
            data_charts=build_data_charts(displayed_data, plot_settings_payload),
            solubility_charts=solubility_charts,
            preview_rows=preview_rows(displayed_data),
            warnings=warnings,
        )
    except ExcelParserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Непредвиденная ошибка legacy-анализа")
        raise HTTPException(status_code=500, detail="Внутренняя ошибка анализа") from exc
    finally:
        temp_path.unlink(missing_ok=True)


def _sanitize_preview(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    clean_rows: List[Dict[str, Any]] = []
    for row in rows:
        clean_row = {str(key): _sanitize_preview_value(value) for key, value in row.items()}
        clean_rows.append(clean_row)
    return clean_rows


def _sanitize_preview_value(value: Any) -> Any:
    """Convert one preview value to JSON-safe data without emitting NaN/Inf."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _sanitize_preview_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_preview_value(item) for item in value]
    if isinstance(value, Decimal):
        if not value.is_finite():
            return None
        try:
            converted = float(value)
        except (OverflowError, ValueError):
            return str(value)
        return converted if math.isfinite(converted) else str(value)
    if isinstance(value, Real):
        try:
            converted = float(value)
        except (OverflowError, ValueError):
            return str(value)
        if not math.isfinite(converted):
            return None
        scalar = getattr(value, "item", None)
        return scalar() if callable(scalar) else value
    if isinstance(value, Complex):
        try:
            finite = math.isfinite(float(value.real)) and math.isfinite(float(value.imag))
        except (OverflowError, ValueError):
            finite = False
        if not finite:
            return None
        # JSON has no complex-number type; a string is explicit and lossless.
        return str(value)

    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        missing = False
    if getattr(missing, "ndim", 0) == 0:
        try:
            if bool(missing):
                return None
        except (TypeError, ValueError):
            pass

    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return isoformat()
    scalar = getattr(value, "item", None)
    if callable(scalar):
        try:
            return _sanitize_preview_value(scalar())
        except (TypeError, ValueError):
            pass
    try:
        return str(value)
    except Exception:
        return None


def _suggest_time_column(columns: List[str]) -> str | None:
    candidates = ("время", "time", "timestamp", "дата")
    for column in columns:
        if any(token in column.strip().lower() for token in candidates):
            return column
    return None


def _suggest_unit(column: str) -> str:
    lower = column.lower()
    if "давлен" in lower or "pressure" in lower:
        return "0.1 бар"
    if "темпера" in lower or "temp" in lower:
        return "°C"
    return ""


def _suggest_data_columns(
    dataframe: pd.DataFrame,
    time_column: str | None,
) -> list[DataColumnSchema]:
    """Suggest only columns that contain numeric measurements.

    Free-form comments and status columns used to be marked as required numeric
    data, which made the next ``/api/analyze`` call fail during conversion.
    """

    suggestions: list[DataColumnSchema] = []
    for raw_column in dataframe.columns:
        column = str(raw_column)
        if column == time_column:
            continue
        values = dataframe[raw_column].dropna()
        if values.empty:
            continue
        normalized = (
            values.astype(str)
            .str.replace("\u00a0", "", regex=False)
            .str.replace(" ", "", regex=False)
            .str.replace(",", ".", regex=False)
        )
        numeric_share = float(pd.to_numeric(normalized, errors="coerce").notna().mean())
        if numeric_share < 0.8:
            continue
        suggestions.append(
            DataColumnSchema(column=column, unit=_suggest_unit(column), required=True)
        )
    return suggestions
