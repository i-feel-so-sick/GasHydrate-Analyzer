from __future__ import annotations

from typing import Any

from app.domain.legacy_data import ExperimentalData
from app.domain.legacy_data import LegacySetup
from app.domain.pressure_units import convert_pressure_series
from app.domain.pressure_units import normalize_pressure_unit
from app.schemas import ChartSpec
from app.schemas import PlotSettingsPayload
from app.schemas.common import looks_like_pressure_column
from app.services.solubility_engine import SolubilityResult

PlotlyDict = dict[str, Any]

PALETTE = [
    "#3b82f6",
    "#f97316",
    "#14b8a6",
    "#f43f5e",
    "#8b5cf6",
    "#eab308",
    "#06b6d4",
    "#84cc16",
]

PLOTLY_MARKER_SYMBOLS = {
    "o": "circle",
    "s": "square",
    "^": "triangle-up",
    "D": "diamond",
    "v": "triangle-down",
    "<": "triangle-left",
    ">": "triangle-right",
    "p": "pentagon",
    "h": "hexagon",
    "*": "star",
}


def build_setup(payload) -> LegacySetup:
    return LegacySetup(
        name=payload.name,
        pressure_unit=payload.pressure_unit,
        pressure_coefficient=payload.pressure_coefficient,
        vessel_volume=payload.vessel_volume_ml,
        water_volume=payload.water_volume_ml,
        time_column=payload.time_column,
        data_columns=tuple(column.model_dump() for column in payload.data_columns),
    )


def convert_pressure_for_display(
    data: ExperimentalData,
    setup: LegacySetup,
    settings: PlotSettingsPayload,
) -> ExperimentalData:
    pressure_columns = []
    for column in data.series.keys():
        configured_unit = _get_pressure_source_unit(column, data, setup)
        if looks_like_pressure_column(column) or configured_unit:
            pressure_columns.append(column)

    if not pressure_columns:
        return data

    coefficient = float(getattr(setup, "pressure_coefficient", 1.0) or 1.0)
    target_setting = settings.pressure_display_unit
    target_unit = normalize_pressure_unit(target_setting) if target_setting != "setup" else ""

    converted_series = {name: list(values) for name, values in data.series.items()}
    converted_units = data.units.copy()

    for column in pressure_columns:
        source_unit = _get_pressure_source_unit(column, data, setup)
        raw_series = list(data.series[column])
        if coefficient != 1.0:
            raw_series = [float(value) * coefficient for value in raw_series]

        if target_setting == "setup" or not target_unit or not source_unit:
            converted_series[column] = raw_series
            if source_unit:
                converted_units[column] = source_unit
            continue

        converted_series[column] = convert_pressure_series(raw_series, source_unit, target_unit)
        converted_units[column] = target_unit

    return ExperimentalData(
        hours=list(data.hours),
        series=converted_series,
        units=converted_units,
        metadata=data.metadata.copy(),
    )


def downsample_data(data: ExperimentalData, factor: int) -> ExperimentalData:
    """Apply an explicitly requested factor-based thinning to displayed data."""
    factor = max(1, int(factor))
    if factor == 1 or not data.hours:
        return data

    indices = list(range(0, len(data.hours), factor))
    if indices[-1] != len(data.hours) - 1:
        indices.append(len(data.hours) - 1)
    return ExperimentalData(
        hours=[data.hours[index] for index in indices],
        series={name: [values[index] for index in indices] for name, values in data.series.items()},
        units=data.units.copy(),
        metadata=data.metadata.copy(),
    )


def limit_data_points(data: ExperimentalData, max_points: int) -> ExperimentalData:
    """Limit a dataset while preserving synchronized local extrema.

    Each time bucket contributes the minimum and maximum of every series.  The
    union of their indices is then used for all traces, so narrow pressure
    spikes survive and overlaid charts remain aligned.  The bucket count is
    derived from both the point budget and number of series.
    """
    max_points = int(max_points)
    source_size = len(data.hours)
    if source_size <= max_points:
        return data

    values_by_series = list(data.series.values())
    series_count = len(values_by_series)
    minimum_budget = 2 + 2 * series_count
    if series_count == 0:
        raise ValueError("Нельзя проредить набор без временных рядов")
    if max_points < minimum_budget:
        raise ValueError(
            "Лимит точек графика недостаточен для сохранения экстремумов "
            f"{series_count} сигналов: требуется не менее {minimum_budget}"
        )

    last_index = source_size - 1
    interior_size = source_size - 2
    bucket_count = max(1, (max_points - 2) // (2 * series_count))
    selected_indices = {0, last_index}
    for bucket in range(bucket_count):
        start = 1 + bucket * interior_size // bucket_count
        stop = 1 + (bucket + 1) * interior_size // bucket_count
        if stop <= start:
            continue
        for values in values_by_series:
            minimum = start
            maximum = start
            for index in range(start + 1, stop):
                if values[index] < values[minimum]:
                    minimum = index
                if values[index] > values[maximum]:
                    maximum = index
            selected_indices.add(minimum)
            selected_indices.add(maximum)
    indices = sorted(selected_indices)

    return ExperimentalData(
        hours=[data.hours[index] for index in indices],
        series={name: [values[index] for index in indices] for name, values in data.series.items()},
        units=data.units.copy(),
        metadata=data.metadata.copy(),
    )


def build_data_charts(
    data: ExperimentalData,
    settings: PlotSettingsPayload,
) -> list[ChartSpec]:
    charts: list[ChartSpec] = []
    x_values = list(data.hours)
    marker_symbol = PLOTLY_MARKER_SYMBOLS.get(settings.marker_style, "circle")

    for index, (column, values) in enumerate(data.series.items()):
        unit = data.units.get(column, "").strip()
        color = PALETTE[index % len(PALETTE)]
        label = f"{column} ({unit})" if unit else column
        charts.append(
            ChartSpec(
                id=column,
                title=column,
                description="Временной ряд с интерактивным масштабированием и панорамированием.",
                traces=[
                    {
                        "type": "scattergl",
                        "mode": "lines+markers" if settings.show_markers else "lines",
                        "name": column,
                        "x": x_values,
                        "y": list(values),
                        "line": {"width": settings.line_width, "color": color},
                        "opacity": settings.line_alpha,
                        "marker": {
                            "size": settings.marker_size,
                            "color": color,
                            "symbol": marker_symbol,
                        },
                        "hovertemplate": f"<b>{column}</b><br>Значение: %{{y:.5g}}<extra></extra>",
                    }
                ],
                layout=_base_layout(
                    title=column,
                    yaxis_title=label,
                    show_grid=settings.show_grid,
                    grid_alpha=settings.grid_alpha,
                ),
            )
        )

    return charts


def build_solubility_charts(result: SolubilityResult) -> list[ChartSpec]:
    time_values = result.time_hours.tolist()
    injection_times = [float(result.time_hours[index]) for index in result.injection_indices]
    injection_amounts = [
        float(result.injected_mol[index])
        if len(result.injected_mol) == len(result.time_hours)
        else 0.0
        for index in result.injection_indices
    ]
    vlines = [
        {
            "type": "line",
            "xref": "x",
            "yref": "paper",
            "x0": x_value,
            "x1": x_value,
            "y0": 0,
            "y1": 1,
            "line": {"color": "rgba(248, 113, 113, 0.55)", "width": 1.5, "dash": "dot"},
        }
        for x_value in injection_times
    ]

    pressure_chart = ChartSpec(
        id="pressure",
        title="Давление",
        description="Давление во времени с отметками подкачек газа.",
        traces=[
            {
                "type": "scattergl",
                "mode": "lines",
                "name": "Давление",
                "x": time_values,
                "y": result.pressure_bar.tolist(),
                "meta": {"quantity": "absolute_pressure"},
                "line": {"width": 2.5, "color": "#3b82f6"},
                "hovertemplate": "<b>Давление</b><br>Значение: %{y:.4f} бар<extra></extra>",
            },
            {
                "type": "scattergl",
                "mode": "markers",
                "name": "Детектированная подача",
                "x": [float(result.time_hours[i]) for i in result.injection_indices],
                "y": [float(result.pressure_bar[i]) for i in result.injection_indices],
                "customdata": injection_amounts,
                "meta": {"quantity": "detected_feed"},
                "marker": {
                    "color": "#ef4444",
                    "size": 11,
                    "symbol": "triangle-up",
                    "line": {"width": 1.5, "color": "#7f1d1d"},
                },
                "hovertemplate": (
                    "<b>Детектированная подача</b><br>"
                    "Давление: %{y:.4f} бар<br>"
                    "Наблюдаемый Δn газовой фазы: %{customdata:.6f} моль<extra></extra>"
                ),
            },
        ],
        layout=_base_layout(
            title="Изменение давления во времени",
            yaxis_title="Давление (бар)",
            shapes=vlines,
        ),
    )

    accumulation_chart = ChartSpec(
        id="accumulation",
        title="Накопление CO₂",
        description=(
            "Оценочное накопление CO₂ при закрытом сосуде между подачами. "
            "Точная масса поданного газа требует расходомера или взвешивания."
        ),
        traces=[
            {
                "type": "scattergl",
                "mode": "lines",
                "name": "Всего CO₂ в системе",
                "x": time_values,
                "y": result.total_mol.tolist(),
                "meta": {"quantity": "estimated_total_inventory"},
                "line": {"width": 2.5, "color": "#0f172a"},
                "fill": "tozeroy",
                "fillcolor": "rgba(59, 130, 246, 0.16)",
                "hovertemplate": (
                    "<b>Накопление CO₂</b><br>Значение: %{y:.6f} моль<extra></extra>"
                ),
            },
        ],
        layout=_base_layout(
            title="Накопление CO₂ в системе",
            yaxis_title="Количество CO₂ (моль)",
            shapes=vlines,
        ),
    )

    saturation_chart = ChartSpec(
        id="saturation",
        title="Насыщение",
        description=(
            "Верхняя оценка: 100 × CO₂, отнесённый к раствору / равновесная "
            "ёмкость чистой воды. Гидрат и раствор по одним P и T неразделимы."
        ),
        traces=[
            {
                "type": "scattergl",
                "mode": "lines",
                "name": "Верхняя оценка насыщения",
                "x": time_values,
                "y": result.saturation_pct.tolist(),
                "meta": {"quantity": "saturation_upper_bound"},
                "line": {"width": 2.5, "color": "#06b6d4"},
                "fill": "tozeroy",
                "fillcolor": "rgba(34, 211, 238, 0.18)",
                "hovertemplate": "<b>Насыщение</b><br>Значение: %{y:.3f}%<extra></extra>",
            },
            {
                "type": "scatter",
                "mode": "lines",
                "name": "100% насыщение",
                "x": time_values,
                "y": [100.0] * len(time_values),
                "meta": {"quantity": "saturation_reference"},
                "line": {"width": 2, "color": "#16a34a", "dash": "dash"},
                "hoverinfo": "skip",
            },
        ],
        layout=_base_layout(
            title="Степень насыщения раствора",
            yaxis_title="Насыщение (%)",
            yaxis_range=[0, 110],
            shapes=vlines,
        ),
    )

    return [pressure_chart, accumulation_chart, saturation_chart]


def preview_rows(data: ExperimentalData, limit: int = 10) -> list[dict[str, float]]:
    rows = []
    for index in range(min(limit, len(data.hours))):
        row = {"Часы": float(data.hours[index])}
        for name, values in data.series.items():
            row[name] = float(values[index])
        rows.append(row)
    return rows


def result_summary(result: SolubilityResult) -> dict[str, str]:
    unresolved_final = float(result.unresolved_mol[-1]) if len(result.unresolved_mol) else 0.0
    unresolved_peak = float(result.unresolved_mol.max()) if len(result.unresolved_mol) else 0.0
    balance_error = (
        float(abs(result.mass_balance_residual_mol).max())
        if len(result.mass_balance_residual_mol)
        else 0.0
    )
    detected_feed = float(result.injected_mol.sum()) if len(result.injected_mol) else 0.0
    return {
        "co2_inventory_model": "closed_stage_pressure_jump_estimate",
        "co2_gas_eos": "Peng-Robinson (pure CO2)",
        "co2_solubility_model": "Henry + PR fugacity + Krichevsky-Kasarnovsky",
        "injection_count": str(len(result.injection_indices)),
        "pressure_min_bar": f"{float(result.pressure_bar.min()):.4f}",
        "pressure_max_bar": f"{float(result.pressure_bar.max()):.4f}",
        "saturation_peak_pct": f"{float(result.saturation_pct.max()):.2f}",
        "saturation_upper_bound_peak_pct": f"{float(result.saturation_pct.max()):.2f}",
        "total_co2_final_mol": f"{float(result.total_mol[-1]):.6f}",
        "detected_feed_co2_mol": f"{detected_feed:.6f}",
        "gas_co2_final_mol": f"{float(result.gas_mol[-1]):.6f}",
        "aqueous_co2_upper_bound_final_mol": (f"{float(result.aqueous_upper_bound_mol[-1]):.6f}"),
        "unresolved_co2_final_mol": f"{unresolved_final:.6f}",
        "unresolved_co2_peak_mol": f"{unresolved_peak:.6f}",
        "mass_balance_error_max_abs_mol": f"{balance_error:.3e}",
    }


def _base_layout(
    title: str,
    yaxis_title: str,
    show_grid: bool = True,
    grid_alpha: float = 0.24,
    shapes: list[PlotlyDict] | None = None,
    yaxis_range: list[float] | None = None,
) -> PlotlyDict:
    return {
        "title": {"text": title, "x": 0.03, "font": {"size": 20, "color": "#e5eefc"}},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "#081120",
        "font": {"family": "Manrope, sans-serif", "color": "#bfd3f2"},
        "hovermode": "x unified",
        "dragmode": "pan",
        "margin": {"l": 70, "r": 28, "t": 56, "b": 56},
        "xaxis": {
            "title": "Время (ч)",
            "unifiedhovertitle": {"text": "Время: %{x:.3f} ч"},
            "showgrid": show_grid,
            "gridcolor": f"rgba(148, 163, 184, {grid_alpha})",
            "zeroline": False,
            "showspikes": True,
            "spikemode": "across",
            "spikecolor": "rgba(191, 219, 254, 0.45)",
            "color": "#d6e4ff",
        },
        "yaxis": {
            "title": yaxis_title,
            "showgrid": show_grid,
            "gridcolor": f"rgba(148, 163, 184, {grid_alpha})",
            "zeroline": False,
            "color": "#d6e4ff",
            "range": yaxis_range,
        },
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
            "bgcolor": "rgba(2, 6, 23, 0.35)",
        },
        "shapes": shapes or [],
    }


def _get_pressure_source_unit(column: str, data: ExperimentalData, setup: LegacySetup) -> str:
    raw_parsed_unit = str(data.units.get(column, "")).strip()
    parsed_unit = normalize_pressure_unit(raw_parsed_unit)
    if parsed_unit:
        return parsed_unit
    if raw_parsed_unit and looks_like_pressure_column(column):
        raise ValueError(f"Неизвестная единица давления '{raw_parsed_unit}' для колонки '{column}'")

    for item in setup.data_columns:
        configured_column = str(item.get("column", "")).strip()
        if configured_column != column:
            continue
        raw_configured_unit = str(item.get("unit", "")).strip()
        configured_unit = normalize_pressure_unit(raw_configured_unit)
        if configured_unit:
            return configured_unit
        if raw_configured_unit and looks_like_pressure_column(column):
            raise ValueError(
                f"Неизвестная единица давления '{raw_configured_unit}' для колонки '{column}'"
            )
        return (
            normalize_pressure_unit(setup.pressure_unit)
            if looks_like_pressure_column(column)
            else ""
        )

    if looks_like_pressure_column(column):
        return normalize_pressure_unit(setup.pressure_unit)
    return ""
