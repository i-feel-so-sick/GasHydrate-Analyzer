"""DTO настройки эксперимента и параметров визуализации."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel
from pydantic import BeforeValidator
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator

from app.domain.pressure_units import normalize_pressure_unit
from app.schemas.common import DataColumnSchema
from app.schemas.common import NonEmptyString
from app.schemas.common import reject_boolean_number

MAX_DATA_COLUMNS = 256

PositiveFiniteFloat = Annotated[
    float,
    BeforeValidator(reject_boolean_number),
    Field(gt=0, allow_inf_nan=False),
]
UnitFraction = Annotated[
    float,
    BeforeValidator(reject_boolean_number),
    Field(ge=0, le=1, allow_inf_nan=False),
]
PositiveInteger = Annotated[
    int,
    BeforeValidator(reject_boolean_number),
    Field(ge=1),
]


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

    installation: NonEmptyString | None = None
    gas: NonEmptyString | None = None
    gas_fraction_a: UnitFraction | None = None
    promoter: NonEmptyString | None = None
    electrolyte: NonEmptyString | None = None
    electrolyte_mass_fraction: UnitFraction | None = None
    method: NonEmptyString | None = None
    reactor_volume_m3: PositiveFiniteFloat | None = None
    stoichiometric_number: PositiveFiniteFloat | None = None
    m_s_g: PositiveFiniteFloat | None = None
    m_g_g: PositiveFiniteFloat | None = None


class SetupPayload(BaseModel):
    """Полный payload формы настройки, отправляемый с файлом на анализ.

    Расширен полем ``experiment`` для новой структуры (ТЗ §1–§7). Старые поля
    (``vessel_volume_ml``, ``water_volume_ml``) оставлены для обратной
    совместимости со старой вкладкой «Растворимость CO₂» — новая
    функциональность использует ``experiment``.
    """

    name: NonEmptyString = "Web setup"
    pressure_unit: NonEmptyString = "0.1 бар"
    pressure_coefficient: PositiveFiniteFloat = 1.0
    vessel_volume_ml: PositiveFiniteFloat = 150.0
    water_volume_ml: PositiveFiniteFloat = 100.0
    time_column: NonEmptyString = "Время"
    data_columns: list[DataColumnSchema] = Field(
        default_factory=list,
        max_length=MAX_DATA_COLUMNS,
    )
    experiment: ExperimentConfigPayload = Field(default_factory=ExperimentConfigPayload)

    @field_validator("pressure_unit")
    @classmethod
    def validate_pressure_unit(cls, value: str) -> str:
        """Reject unsupported pressure units before legacy analysis starts."""
        normalized = normalize_pressure_unit(value)
        if not normalized:
            raise ValueError(
                "Неизвестная единица давления. Используйте 0.1 бар, бар, кПа, "
                "МПа, Па, атм, psi или мм рт. ст."
            )
        return normalized

    @model_validator(mode="after")
    def validate_setup_consistency(self) -> SetupPayload:
        """Validate physical volumes and an unambiguous parsing schema in O(n)."""
        if self.water_volume_ml >= self.vessel_volume_ml:
            raise ValueError("Объём воды должен быть меньше полного объёма сосуда")

        time_key = self.time_column.casefold()
        seen_columns: set[str] = set()
        for item in self.data_columns:
            column_key = item.column.casefold()
            if column_key == time_key:
                raise ValueError(f"Колонка данных '{item.column}' совпадает с колонкой времени")
            if column_key in seen_columns:
                raise ValueError(f"Колонка данных '{item.column}' указана несколько раз")
            seen_columns.add(column_key)
        return self


class PlotSettingsPayload(BaseModel):
    """Настройки визуального отображения графиков."""

    line_width: PositiveFiniteFloat = 2.0
    line_alpha: UnitFraction = 0.85
    show_markers: bool = False
    marker_size: PositiveFiniteFloat = 4.0
    marker_style: NonEmptyString = "o"
    show_grid: bool = True
    grid_alpha: UnitFraction = 0.25
    pressure_display_unit: NonEmptyString = "бар"
    signal_downsample_factor: PositiveInteger = 1

    @field_validator("pressure_display_unit")
    @classmethod
    def validate_pressure_display_unit(cls, value: str) -> str:
        """Accept the setup unit sentinel or a known pressure unit."""
        if value.strip().lower() == "setup":
            return "setup"
        normalized = normalize_pressure_unit(value)
        if not normalized:
            raise ValueError(
                "Неизвестная единица отображения давления. Используйте setup "
                "или поддерживаемую единицу давления."
            )
        return normalized
