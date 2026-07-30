"""
DTO эндпоинта расчёта массопереноса (ТЗ §7).

Вход: ссылка на загруженный файл (``file_token``), конфигурация эксперимента
и два маркера — начало и конец процесса гидратообразования.

Выход: все 17 промежуточных величин из §7.3–7.16 + итоговые $K_g$, $K_s$.
Отдельный модуль вынесен заранее, чтобы в Итерации 4 добавить только функцию
расчёта без правок API/схем.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel
from pydantic import BeforeValidator
from pydantic import Field

from app.schemas.common import NonEmptyString
from app.schemas.common import reject_boolean_number
from app.schemas.setup import ExperimentConfigPayload

FiniteFloat = Annotated[
    float,
    BeforeValidator(reject_boolean_number),
    Field(allow_inf_nan=False),
]


class MarkerPointPayload(BaseModel):
    """Маркер точки на временной оси.

    Клиент передаёт ``timestamp_iso`` (точный ISO-timestamp выбранной строки
    данных) и опционально — значения $P$ и $T$, уже снятые с графика. Сервер
    валидирует и при расхождении с исходными данными выбирает значения из
    файла.

    Attributes:
        timestamp_iso: ISO-timestamp точки.
        pressure_kpa: Legacy-поле для давления на момент точки. В текущем
            расчёте сервер не доверяет этому значению и берёт давление из
            исходного файла по ``timestamp_iso``. Значение файла трактуется
            как единицы датчика 0.1 бар.
        temperature_c: Температура в °C на момент точки (для сверки).
    """

    timestamp_iso: NonEmptyString
    pressure_kpa: FiniteFloat | None = None
    temperature_c: FiniteFloat | None = None


class TransitionRequest(BaseModel):
    """Запрос на расчёт массопереноса.

    Attributes:
        file_token: Токен файла, ранее загруженного через ``/api/analyze``.
        config: Конфигурация эксперимента (обязательны все поля из §7).
        marker_initial: Маркер начала гидратообразования (§7.4).
        marker_final: Маркер конца процесса (§7.6).
    """

    file_token: NonEmptyString
    config: ExperimentConfigPayload
    marker_initial: MarkerPointPayload
    marker_final: MarkerPointPayload


class TransitionResult(BaseModel):
    """Результат расчёта §7.

    Содержит все промежуточные величины и итоговые $K_g$, $K_s$. Клиент
    использует их для построения чек-листа «от §7.3 до §7.16».
    """

    M_s_kg: FiniteFloat
    M_g_kg: FiniteFloat
    P_ini_Pa: FiniteFloat
    P_fin_Pa: FiniteFloat
    T_ini_K: FiniteFloat
    T_fin_K: FiniteFloat
    delta_P_Pa: FiniteFloat
    delta_T_K: FiniteFloat
    density_solution_kg_m3: FiniteFloat
    molar_mass_gas_kg_mol: FiniteFloat
    molar_mass_solution_kg_mol: FiniteFloat
    V_s_m3: FiniteFloat
    V_g_m3: FiniteFloat
    delta_m_kg: FiniteFloat
    K_coef: FiniteFloat
    m_h_kg: FiniteFloat
    K_g_percent: FiniteFloat
    K_s_percent: FiniteFloat
    warnings: list[str] = Field(default_factory=list)
