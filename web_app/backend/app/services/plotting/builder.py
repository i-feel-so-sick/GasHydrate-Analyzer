"""
Построение Plotly-графиков под профили установок.

Архитектура — стратегия: интерфейс ``ChartBuilder`` получает парсированный
датасет и возвращает список ``ChartSpec``. На уровне установок сейчас
используется единый ``RoleBasedChartBuilder`` — он строит по одному графику
на каждую заявленную роль канала, применяя единую цветовую палитру и общую
ось времени.

Регистрация выполняется в :data:`CHART_BUILDER_REGISTRY` и доступна через
:func:`resolve_chart_builder`. Если для какой-то установки понадобятся
комбинированные графики (например, фазовая диаграмма P-T), можно объявить
свой подкласс ``ChartBuilder`` и подменить запись в реестре.
"""

from __future__ import annotations

from abc import ABC
from abc import abstractmethod
from dataclasses import dataclass
from dataclasses import field
from typing import Final

from app.domain.channel import ChannelRole
from app.domain.errors import NotFoundError
from app.domain.installation import InstallationKey
from app.schemas.common import ChartSpec
from app.services.parsing.parser import ParsedDataset
from visualize_app.utils.pressure_units import convert_pressure_series
from visualize_app.utils.pressure_units import normalize_pressure_unit

#: Цветовая палитра для графиков. Цвет выбирается циклически по индексу роли.
PALETTE: Final[tuple[str, ...]] = (
    "#3b82f6",  # blue
    "#f97316",  # orange
    "#14b8a6",  # teal
    "#f43f5e",  # rose
    "#8b5cf6",  # violet
    "#eab308",  # yellow
    "#06b6d4",  # cyan
    "#84cc16",  # lime
)


#: Палитра осей для тёмной темы графиков.
_DARK_AXIS = {
    "showgrid": True,
    "gridcolor": "rgba(148, 163, 184, 0.24)",
    "zeroline": False,
    "color": "#d6e4ff",
}

_PRESSURE_DISPLAY_UNIT: Final[str] = "бар"


@dataclass(frozen=True)
class RoleChartConfig:
    """Конфигурация одного графика, соответствующего роли канала.

    Attributes:
        role: Роль канала, из которой берутся данные.
        title: Заголовок графика.
        color: Цвет линии (HEX).
    """

    role: ChannelRole
    title: str
    color: str


class ChartBuilder(ABC):
    """Интерфейс построения графиков для одной установки.

    Attributes:
        installation_key: Ключ установки, для которой строит графики.
    """

    installation_key: InstallationKey

    @abstractmethod
    def build(self, dataset: ParsedDataset) -> list[ChartSpec]:
        """Построить графики по распарсенному датасету.

        Args:
            dataset: Датасет, возвращённый ``DataParser``.

        Returns:
            Список ``ChartSpec`` в нужном для установки порядке. Каждый
            спецификатор имеет заполненное поле ``role`` — клиент использует
            его для кросс-синхронизации маркеров.
        """


@dataclass(frozen=True)
class RoleBasedChartBuilder(ChartBuilder):
    """Универсальный билдер: один график на каждую заданную роль.

    Attributes:
        installation_key: Ключ установки.
        charts: Конфигурации графиков в порядке отображения.
    """

    installation_key: InstallationKey
    charts: tuple[RoleChartConfig, ...] = field(default_factory=tuple)

    def build(self, dataset: ParsedDataset) -> list[ChartSpec]:
        specs: list[ChartSpec] = []
        hours = list(dataset.hours)
        timestamps = list(dataset.timestamps_iso)
        for config in self.charts:
            series = dataset.get(config.role)
            if series is None:
                continue
            specs.append(
                _make_timeseries_spec(
                    role=config.role,
                    title=config.title,
                    color=config.color,
                    hours=hours,
                    timestamps_iso=timestamps,
                    series_label=series.column,
                    series_values=list(series.values),
                    unit=series.unit,
                )
            )
        return specs


def _make_timeseries_spec(
    *,
    role: ChannelRole,
    title: str,
    color: str,
    hours: list[float],
    timestamps_iso: list[str],
    series_label: str,
    series_values: list[float],
    unit: str,
) -> ChartSpec:
    """Собрать ``ChartSpec`` для одной временной серии.

    Args:
        role: Роль канала (идёт в поле ``ChartSpec.role``).
        title: Заголовок графика.
        color: HEX-цвет линии.
        hours: Ось X (часы от начала эксперимента).
        timestamps_iso: ISO-timestamp-ы той же длины — ``customdata`` для hover
            и клика.
        series_label: Имя колонки из файла (для легенды/hover).
        series_values: Значения серии.
        unit: Единица измерения (для подписи оси Y).

    Returns:
        Экземпляр :class:`ChartSpec`.
    """
    display_values, display_unit = _display_series(role, series_values, unit)
    y_label = f"{series_label} ({display_unit})" if display_unit else series_label
    return ChartSpec(
        id=f"{role.value}",
        title=title,
        description="Клик по графику фиксирует точку на всех временных осях.",
        role=role.value,
        traces=[
            {
                "type": "scattergl",
                "mode": "lines",
                "name": series_label,
                "x": hours,
                "y": display_values,
                "customdata": timestamps_iso,
                "line": {"width": 2, "color": color},
                "hovertemplate": (
                    f"<b>{series_label}</b><br>"
                    "Час: %{x:.4f}<br>"
                    f"Значение: %{{y:.5g}}{(' ' + display_unit) if display_unit else ''}<br>"
                    "Время: %{customdata}<extra></extra>"
                ),
            }
        ],
        layout={
            "title": {
                "text": title,
                "x": 0.03,
                "font": {"size": 18, "color": "#e5eefc"},
            },
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "#081120",
            "font": {"family": "Manrope, sans-serif", "color": "#bfd3f2"},
            "hovermode": "x unified",
            "dragmode": "pan",
            "margin": {"l": 68, "r": 24, "t": 52, "b": 52},
            "xaxis": {**_DARK_AXIS, "title": "Время (ч)"},
            "yaxis": {**_DARK_AXIS, "title": y_label},
            "shapes": [],
        },
    )


def _display_series(
    role: ChannelRole,
    values: list[float],
    unit: str,
) -> tuple[list[float], str]:
    """Подготовить значения для отображения, не меняя исходные данные расчёта.

    Давление в лабораторных файлах хранится как ``0.1 бар``. Для пользователя
    на графике это неудобно: значение 194.589 должно отображаться как
    19.4589 бар. Расчёт §7 всё равно заново читает исходный файл по timestamp,
    поэтому здесь безопасно конвертировать только визуальный ряд Plotly.
    """
    if role is not ChannelRole.PRESSURE:
        return values, unit

    source_unit = normalize_pressure_unit(unit)
    if not source_unit:
        return values, unit

    return convert_pressure_series(
        values, source_unit, _PRESSURE_DISPLAY_UNIT
    ), _PRESSURE_DISPLAY_UNIT


# ---------------------------------------------------------------------------
# Реестр билдеров
# ---------------------------------------------------------------------------


def _autoclave_builder() -> RoleBasedChartBuilder:
    """Билдер для «Автоклава» (ТЗ §5.1): давление, T газа, T жидкости."""
    return RoleBasedChartBuilder(
        installation_key=InstallationKey.AUTOCLAVE,
        charts=(
            RoleChartConfig(ChannelRole.PRESSURE, "Давление", PALETTE[0]),
            RoleChartConfig(ChannelRole.GAS_TEMPERATURE, "Температура газа", PALETTE[1]),
            RoleChartConfig(ChannelRole.LIQUID_TEMPERATURE, "Температура жидкости", PALETTE[2]),
        ),
    )


def _optical_cell_builder() -> RoleBasedChartBuilder:
    """Билдер для «Смотрового окна» (ТЗ §5.2): давление + 6 термопар."""
    temperature_roles = (
        (ChannelRole.TEMPERATURE_1, "Температура 1"),
        (ChannelRole.TEMPERATURE_2, "Температура 2"),
        (ChannelRole.TEMPERATURE_3, "Температура 3"),
        (ChannelRole.TEMPERATURE_4, "Температура 4"),
        (ChannelRole.TEMPERATURE_5, "Температура 5"),
        (ChannelRole.TEMPERATURE_6, "Температура 6"),
    )
    charts = [RoleChartConfig(ChannelRole.PRESSURE, "Давление", PALETTE[0])]
    for index, (role, title) in enumerate(temperature_roles, start=1):
        charts.append(RoleChartConfig(role, title, PALETTE[index % len(PALETTE)]))
    return RoleBasedChartBuilder(
        installation_key=InstallationKey.OPTICAL_CELL,
        charts=tuple(charts),
    )


def _cube_builder() -> RoleBasedChartBuilder:
    """Билдер для «Кубика» (ТЗ §5.3) — заглушка."""
    return RoleBasedChartBuilder(
        installation_key=InstallationKey.CUBE,
        charts=(),
    )


def _small_setup_builder() -> RoleBasedChartBuilder:
    """Билдер для «Малой установки» (ТЗ §5.4): 5 графиков."""
    return RoleBasedChartBuilder(
        installation_key=InstallationKey.SMALL_SETUP,
        charts=(
            RoleChartConfig(ChannelRole.PRESSURE, "Давление", PALETTE[0]),
            RoleChartConfig(ChannelRole.GAS_TEMPERATURE, "Температура газа", PALETTE[1]),
            RoleChartConfig(ChannelRole.LIQUID_TEMPERATURE, "Температура жидкости", PALETTE[2]),
            RoleChartConfig(ChannelRole.BOX_TEMPERATURE, "Температура короба", PALETTE[3]),
            RoleChartConfig(ChannelRole.ROOM_TEMPERATURE, "Температура комнаты", PALETTE[4]),
        ),
    )


def _barrel_builder() -> RoleBasedChartBuilder:
    """Билдер для «Бочки» (ТЗ §5.5): 4 графика."""
    return RoleBasedChartBuilder(
        installation_key=InstallationKey.BARREL,
        charts=(
            RoleChartConfig(ChannelRole.PRESSURE, "Давление", PALETTE[0]),
            RoleChartConfig(ChannelRole.GAS_TEMPERATURE, "Температура газа", PALETTE[1]),
            RoleChartConfig(ChannelRole.LIQUID_TEMPERATURE, "Температура жидкости", PALETTE[2]),
            RoleChartConfig(ChannelRole.ROOM_TEMPERATURE, "Температура комнаты", PALETTE[3]),
        ),
    )


CHART_BUILDER_REGISTRY: dict[InstallationKey, ChartBuilder] = {
    InstallationKey.AUTOCLAVE: _autoclave_builder(),
    InstallationKey.OPTICAL_CELL: _optical_cell_builder(),
    InstallationKey.CUBE: _cube_builder(),
    InstallationKey.SMALL_SETUP: _small_setup_builder(),
    InstallationKey.BARREL: _barrel_builder(),
}


def resolve_chart_builder(installation_key: str) -> ChartBuilder:
    """Получить билдер для установки по её строковому ключу.

    Args:
        installation_key: Строковое значение :class:`InstallationKey`.

    Returns:
        Соответствующий ``ChartBuilder``.

    Raises:
        NotFoundError: Если билдер не зарегистрирован.
    """
    try:
        key_enum = InstallationKey(installation_key)
    except ValueError as exc:
        raise NotFoundError(f"Нет билдера графиков для установки '{installation_key}'") from exc
    builder = CHART_BUILDER_REGISTRY.get(key_enum)
    if builder is None:
        raise NotFoundError(f"Нет билдера графиков для установки '{installation_key}'")
    return builder
