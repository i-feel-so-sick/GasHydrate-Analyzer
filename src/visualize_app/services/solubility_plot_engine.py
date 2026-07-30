"""
CO2 solubility plotting helpers.

Provides the same three standalone figures as `solubility.ipynb`:
  1. Pressure over time with injection markers
  2. Accumulated CO2 inventory with injection events
  3. Solution saturation percentage

Each function returns a Matplotlib `Figure` suitable for embedding
into CustomTkinter via `FigureCanvasTkAgg`.
"""

from __future__ import annotations

import logging
from typing import Optional

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.figure import Figure

from visualize_app.models import PlotSettings
from visualize_app.services.solubility_engine import SolubilityResult

logger = logging.getLogger(__name__)

plt.style.use("seaborn-v0_8-whitegrid")
plt.rcParams["font.family"] = "DejaVu Sans"
plt.rcParams["axes.unicode_minus"] = False


def _set_xlim(ax, time):
    """Clamp the X axis to finite data with a minimal outer margin."""
    time = np.asarray(time, dtype=float)
    if time.ndim != 1 or time.size == 0:
        raise ValueError("Для графика требуется хотя бы одна точка времени")
    if not np.all(np.isfinite(time)):
        raise ValueError("Время для графика содержит NaN или Inf")
    t0 = float(time.min())
    t1 = float(time.max())
    span = t1 - t0
    # Matplotlib warns and substitutes an arbitrary range when both limits are
    # identical (a valid one-row experiment). Give that case a stable window.
    margin = span * 0.01 if span > 0 else max(abs(t0) * 0.01, 0.01)
    ax.set_xlim([t0 - margin, t1 + margin])


def _validated_plot_data(
    result: SolubilityResult, value_attribute: str
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    """Return aligned finite arrays and safe injection indices for plotting."""
    time = np.asarray(result.time_hours, dtype=float)
    values = np.asarray(getattr(result, value_attribute), dtype=float)
    if time.ndim != 1 or values.ndim != 1:
        raise ValueError("Данные графика должны быть одномерными")
    if time.size == 0:
        raise ValueError("Для графика требуется хотя бы одна точка")
    if len(values) != len(time):
        raise ValueError("Время и значения графика имеют разную длину")
    if not np.all(np.isfinite(time)) or not np.all(np.isfinite(values)):
        raise ValueError("Данные графика содержат NaN или Inf")

    injection_indices: list[int] = []
    for raw_index in result.injection_indices:
        if isinstance(raw_index, bool):
            raise ValueError("Некорректный индекс подкачки газа")
        try:
            numeric_index = float(raw_index)
        except (TypeError, ValueError) as exc:
            raise ValueError("Некорректный индекс подкачки газа") from exc
        if not numeric_index.is_integer():
            raise ValueError("Некорректный индекс подкачки газа")
        index = int(numeric_index)
        if index < 0 or index >= len(time):
            raise ValueError("Индекс подкачки газа выходит за границы данных")
        injection_indices.append(index)

    return time, values, injection_indices


def create_pressure_plot(
    result: SolubilityResult,
    settings: Optional[PlotSettings] = None,
) -> Figure:
    """
    Plot 1: pressure vs. time.

    Red triangles mark gas injection events.
    Red dotted vertical lines indicate injection timestamps.
    """
    s = settings or PlotSettings()
    # Build figures through the object-oriented API so a failed plot is not
    # retained in pyplot's global figure registry.
    fig = Figure(figsize=(14, 5), dpi=100)
    ax = fig.subplots()

    time, pressure, injection_indices = _validated_plot_data(result, "pressure_bar")

    line_kwargs = {
        "color": "blue",
        "linewidth": s.line_width,
        "alpha": s.line_alpha,
        "label": "Давление",
    }
    if s.show_markers:
        line_kwargs.update(marker=s.marker_style, markersize=s.marker_size)
    ax.plot(
        time,
        pressure,
        **line_kwargs,
    )

    if injection_indices:
        idx = injection_indices
        ax.scatter(
            time[idx],
            pressure[idx],
            color="red",
            s=150,
            marker="^",
            zorder=5,
            label="Подкачка газа",
            edgecolors="darkred",
            linewidths=2,
        )
        for i in idx:
            ax.axvline(x=time[i], color="red", linestyle=":", linewidth=2, alpha=0.5)

    ax.set_xlabel("Время (ч)", fontsize=12, fontweight="bold")
    ax.set_ylabel("Давление (бар)", fontsize=13, fontweight="bold")
    ax.set_title("Изменение давления во времени", fontsize=14, fontweight="bold", pad=15)
    if s.show_grid:
        ax.grid(True, alpha=s.grid_alpha, linestyle="--")
    ax.legend(fontsize=11, loc="best")
    _set_xlim(ax, time)

    fig.tight_layout()
    return fig


def create_accumulation_plot(
    result: SolubilityResult,
    settings: Optional[PlotSettings] = None,
) -> Figure:
    """
    Plot 2: accumulated CO2 inventory including injection events.

    The blue line and fill area show total CO2 in the system.
    Dotted vertical lines mark injection timestamps.
    """
    s = settings or PlotSettings()
    fig = Figure(figsize=(14, 5), dpi=100)
    ax = fig.subplots()

    time, total_mol, injection_indices = _validated_plot_data(result, "total_mol")

    line_kwargs = {
        "color": "darkblue",
        "linewidth": s.line_width,
        "alpha": s.line_alpha,
        "label": "Всего CO₂ в системе",
    }
    if s.show_markers:
        line_kwargs.update(marker=s.marker_style, markersize=s.marker_size)
    ax.plot(
        time,
        total_mol,
        **line_kwargs,
    )
    ax.fill_between(time, 0, total_mol, alpha=0.2, color="blue")

    if injection_indices:
        for i in injection_indices:
            ax.axvline(x=time[i], color="red", linestyle=":", linewidth=2, alpha=0.5)

    ax.set_xlabel("Время (ч)", fontsize=12, fontweight="bold")
    ax.set_ylabel("Всего CO₂ (моль)", fontsize=13, fontweight="bold")
    ax.set_title(
        "Накопление CO₂ в системе (с учетом подкачек)", fontsize=14, fontweight="bold", pad=15
    )
    if s.show_grid:
        ax.grid(True, alpha=s.grid_alpha, linestyle="--")
    ax.legend(fontsize=11, loc="best")
    _set_xlim(ax, time)
    ax.set_ylim(bottom=0)

    fig.tight_layout()
    return fig


def create_saturation_plot(
    result: SolubilityResult,
    settings: Optional[PlotSettings] = None,
) -> Figure:
    """
    Plot 3: solution saturation percentage.

    The green dashed horizontal line marks the 100% saturation limit.
    """
    s = settings or PlotSettings()
    fig = Figure(figsize=(14, 5), dpi=100)
    ax = fig.subplots()

    time, saturation, injection_indices = _validated_plot_data(result, "saturation_pct")

    line_kwargs = {
        "color": "cyan",
        "linewidth": s.line_width,
        "alpha": s.line_alpha,
        "label": "Степень насыщения",
    }
    if s.show_markers:
        line_kwargs.update(marker=s.marker_style, markersize=s.marker_size)
    ax.plot(
        time,
        saturation,
        **line_kwargs,
    )
    ax.axhline(
        y=100, color="green", linestyle="--", linewidth=2.5, alpha=0.8, label="100% насыщение"
    )
    ax.fill_between(time, 0, saturation, alpha=0.2, color="cyan")

    if injection_indices:
        for i in injection_indices:
            ax.axvline(x=time[i], color="red", linestyle=":", linewidth=2, alpha=0.5)

    ax.set_xlabel("Время (ч)", fontsize=12, fontweight="bold")
    ax.set_ylabel("Степень насыщения (%)", fontsize=13, fontweight="bold")
    ax.set_title("Степень насыщения раствора", fontsize=14, fontweight="bold", pad=15)
    if s.show_grid:
        ax.grid(True, alpha=s.grid_alpha, linestyle="--")
    # Keep the 100% reference visible without clipping an actual oversaturation
    # value (the previous fixed 0..110 window could hide calculation spikes).
    saturation_min = float(np.min(saturation))
    saturation_max = float(np.max(saturation))
    lower_limit = min(0.0, saturation_min * 1.05)
    upper_limit = max(110.0, saturation_max * 1.05)
    if upper_limit <= lower_limit:
        upper_limit = lower_limit + 1.0
    ax.set_ylim(lower_limit, upper_limit)
    ax.legend(fontsize=11, loc="best")
    _set_xlim(ax, time)

    fig.tight_layout()
    return fig


def apply_plot_settings(figure: Figure, settings: PlotSettings) -> None:
    """Restyle cached solubility figures without repeating the physical calculation."""
    primary_labels = {
        "Давление",
        "Всего CO₂ в системе",
        "Степень насыщения",
    }
    for ax in figure.get_axes():
        if settings.show_grid:
            ax.grid(True, alpha=settings.grid_alpha, linestyle="--")
        else:
            ax.grid(False)
        for line in ax.get_lines():
            if line.get_label() not in primary_labels:
                continue
            line.set_linewidth(settings.line_width)
            line.set_alpha(settings.line_alpha)
            line.set_marker(settings.marker_style if settings.show_markers else "None")
            line.set_markersize(settings.marker_size)


def apply_plot_theme(figure: Figure, dark_mode: bool) -> None:
    """Keep the primary solubility curves readable in both UI themes."""
    colors = (
        {
            "Давление": "#60a5fa",
            "Всего CO₂ в системе": "#93c5fd",
            "Степень насыщения": "#22d3ee",
            "100% насыщение": "#4ade80",
        }
        if dark_mode
        else {
            "Давление": "#2563eb",
            "Всего CO₂ в системе": "#1e3a8a",
            "Степень насыщения": "#0891b2",
            "100% насыщение": "#15803d",
        }
    )
    for ax in figure.get_axes():
        for line in ax.get_lines():
            label = line.get_label()
            color = colors.get(label) if isinstance(label, str) else None
            if color:
                line.set_color(color)


__all__ = [
    "apply_plot_settings",
    "apply_plot_theme",
    "create_pressure_plot",
    "create_accumulation_plot",
    "create_saturation_plot",
]
