"""DTO настройки эксперимента и параметров визуализации."""

from __future__ import annotations

from pydantic import BaseModel
from pydantic import Field

from .common import DataColumnSchema


class ExperimentConfigPayload(BaseModel):
    """Конфигурация эксперимента: установка, газ, раствор, массы (ТЗ §1–§7).

    Поля опциональны на уровне API, но при запросе расчёта массопереноса
    (``/api/transition``) обязательны. Маппинг проверяется в доменном слое.

    Attributes:
        installation: Ключ установки (см. ``InstallationKey``).
        gas: Ключ газа (см. ``GasKey``). Для смесей — ``mix_*``.
        gas_fraction_a: Молярная доля первого компонента смеси, [0, 1].
            Игнорируется для чистых газов.
        promoter: Ключ промоутера или ``None``.
        electrolyte: Ключ электролита или ``"none"`` для чистой воды.
        electrolyte_mass_fraction: Массовая доля соли, [0, 1].
        method: Ключ выбранной методики (``MethodKey``).
        reactor_volume_m3: Объём реактора, м³. Задаётся пользователем.
        stoichiometric_number: Стехиометрическое число гидратации $N$
            (ТЗ §7.14).
        m_s_g: Масса залитого раствора, г (ТЗ §7.1).
        m_g_g: Масса закачанного газа, г (ТЗ §7.2).
    """

    installation: str | None = None
    gas: str | None = None
    gas_fraction_a: float | None = None
    promoter: str | None = None
    electrolyte: str | None = None
    electrolyte_mass_fraction: float | None = None
    method: str | None = None
    reactor_volume_m3: float | None = None
    stoichiometric_number: float | None = None
    m_s_g: float | None = None
    m_g_g: float | None = None


class SetupPayload(BaseModel):
    """Полный payload формы настройки, отправляемый с файлом на анализ.

    Расширен полем ``experiment`` для новой структуры (ТЗ §1–§7). Старые поля
    (``vessel_volume_ml``, ``water_volume_ml``) оставлены для обратной
    совместимости со старой вкладкой «Растворимость CO₂» — новая
    функциональность использует ``experiment``.
    """

    name: str = "Web setup"
    pressure_unit: str = "0.1 бар"
    pressure_coefficient: float = 1.0
    vessel_volume_ml: float = 150.0
    water_volume_ml: float = 100.0
    time_column: str = "Время"
    data_columns: list[DataColumnSchema] = Field(default_factory=list)
    experiment: ExperimentConfigPayload = Field(default_factory=ExperimentConfigPayload)


class PlotSettingsPayload(BaseModel):
    """Настройки визуального отображения графиков."""

    line_width: float = 2.0
    line_alpha: float = 0.85
    show_markers: bool = False
    marker_size: float = 4.0
    marker_style: str = "o"
    show_grid: bool = True
    grid_alpha: float = 0.25
    pressure_display_unit: str = "бар"
    signal_downsample_factor: int = 1
