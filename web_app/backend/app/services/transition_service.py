"""
Сервис расчёта массопереноса ``§7`` по данным из UI.

Задача — связать DTO-слой (``TransitionRequest``) с доменной функцией
:func:`app.domain.transition.compute_transition`. Сервис:

* превращает строковые ключи (установка/газ/электролит) в доменные сущности;
* при необходимости подтягивает из файла по ``file_token`` значения $P$ и $T$
  в выбранных пользователем маркерах, чтобы клиенту можно было не доверять
  его собственным значениям (frontend → backend — источник истины);
* вызывает чистую ``compute_transition`` и возвращает DTO результата.

Слой не знает про FastAPI — удобен для юнит-тестов.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.domain.channel import ChannelRole
from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.domain.gas import resolve_gas
from app.domain.installation import resolve_installation
from app.domain.solution import resolve_solution
from app.domain.transition import TransitionInputs
from app.domain.transition import TransitionResult as DomainTransitionResult
from app.domain.transition import compute_transition
from app.schemas.transition import MarkerPointPayload
from app.schemas.transition import TransitionRequest
from app.schemas.transition import TransitionResult as TransitionResultDTO
from app.services.parsing.excel_parser import ExcelDataParser
from app.services.parsing.parser import DataParser
from app.services.parsing.parser import ParsedDataset


@dataclass(frozen=True)
class _MarkerValues:
    """Значения давления и температуры, найденные в точке маркера."""

    pressure_kpa: float
    temperature_c: float


class TransitionService:
    """Связующий слой между DTO расчёта и доменной функцией.

    Attributes:
        parser: Парсер файлов; по умолчанию ``ExcelDataParser``.
    """

    def __init__(self, *, parser: DataParser | None = None) -> None:
        self._parser: DataParser = parser or ExcelDataParser()

    def compute(self, *, request: TransitionRequest, file_path: Path) -> TransitionResultDTO:
        """Выполнить расчёт §7 по загруженному файлу и параметрам.

        Args:
            request: DTO с конфигурацией эксперимента и двумя маркерами.
            file_path: Путь к исходному файлу, ранее закэшированному по
                ``file_token``.

        Returns:
            :class:`TransitionResultDTO` с результатом §7.3–§7.16.

        Raises:
            NotFoundError: Неизвестные ключи установки/газа/электролита.
            ValidationError: Пропущены обязательные параметры (массы, объём,
                $N$) или точки маркеров не находятся в файле.
        """
        config = request.config
        installation_key = _require(config.installation, "installation")
        gas_key = _require(config.gas, "gas")
        method_key = config.method  # используется пока только для audit-лога.

        installation = resolve_installation(installation_key)
        gas = resolve_gas(gas_key, fraction_a=config.gas_fraction_a)
        solution = resolve_solution(
            config.electrolyte, mass_fraction=config.electrolyte_mass_fraction
        )

        reactor_volume = _require(config.reactor_volume_m3, "reactor_volume_m3")
        stoichiometric_number = _require(config.stoichiometric_number, "stoichiometric_number")
        m_s_g = _require(config.m_s_g, "m_s_g")
        m_g_g = _require(config.m_g_g, "m_g_g")

        dataset = self._parser.parse(file_path, profile=installation.channel_profile())
        initial = _resolve_marker(dataset, request.marker_initial)
        final = _resolve_marker(dataset, request.marker_final)

        inputs = TransitionInputs(
            gas=gas,
            solution=solution,
            reactor_volume_m3=reactor_volume,
            stoichiometric_number=stoichiometric_number,
            m_s_g=m_s_g,
            m_g_g=m_g_g,
            P_ini_kPa=initial.pressure_kpa,
            T_ini_C=initial.temperature_c,
            P_fin_kPa=final.pressure_kpa,
            T_fin_C=final.temperature_c,
        )

        domain_result = compute_transition(inputs)
        _ = method_key  # зарезервировано для логирования/аудита.
        return _to_dto(domain_result)


def _require(value: object, field_name: str) -> object:
    """Убедиться, что обязательное поле ``TransitionRequest`` не пустое."""
    if value is None:
        raise ValidationError(f"Для расчёта §7 нужно заполнить поле '{field_name}'")
    return value


def _resolve_marker(dataset: ParsedDataset, marker: MarkerPointPayload) -> _MarkerValues:
    """Найти ближайшую к маркеру строку файла и вернуть $P$, $T$.

    Стратегия: пользователь передаёт ISO-timestamp точки, выбранной кликом на
    графике. Благодаря тому, что :class:`ParsedDataset` возвращает
    синхронизированные ``timestamps_iso``/``hours``/``series``, мы
    детерминированно находим нужную строку и читаем давление/температуру прямо
    из файла — это устойчиво к тому, что клиент может прислать неточный y.

    Args:
        dataset: Датасет, прочитанный под профиль установки.
        marker: Маркер с ``timestamp_iso`` (обязательно).

    Returns:
        Значения в кПа и °C из соответствующей строки.

    Raises:
        ValidationError: Если в датасете нет нужной серии или timestamp не
            попадает в интервал файла.
    """
    timestamps = dataset.timestamps_iso
    if not timestamps:
        raise ValidationError("Датасет пуст, маркер не может быть привязан")

    index = _index_of_timestamp(timestamps, marker.timestamp_iso)

    pressure_series = dataset.get(ChannelRole.PRESSURE)
    if pressure_series is None:
        raise ValidationError("В файле отсутствует канал давления, расчёт §7 невозможен")

    temperature_series = dataset.get(ChannelRole.GAS_TEMPERATURE) or dataset.get(
        ChannelRole.LIQUID_TEMPERATURE
    )
    if temperature_series is None:
        raise ValidationError(
            "В файле отсутствует канал температуры (газ/жидкость) — расчёт §7 невозможен"
        )

    return _MarkerValues(
        pressure_kpa=float(pressure_series.values[index]),
        temperature_c=float(temperature_series.values[index]),
    )


def _index_of_timestamp(timestamps: tuple[str, ...], target_iso: str) -> int:
    """Найти индекс timestamp-а или ближайший слева.

    Клиент обязан присылать timestamp, существующий в файле. Но мы защитно
    реализуем nearest-match через ``bisect``: это делает API устойчивым к
    небольшому округлению на фронте.

    Args:
        timestamps: Упорядоченный кортеж ISO-timestamp-ов из файла.
        target_iso: Искомый timestamp.

    Returns:
        Индекс строки.

    Raises:
        ValidationError: Если timestamp раньше первой точки файла.
    """
    if target_iso in timestamps:
        return timestamps.index(target_iso)

    # Точного совпадения нет — ищем ближайший по времени.
    try:
        target_dt = datetime.fromisoformat(target_iso)
    except ValueError as exc:
        raise ValidationError(f"Неверный формат timestamp: {target_iso!r}") from exc

    position = bisect.bisect_left(list(timestamps), target_iso)
    if position == 0:
        first_dt = datetime.fromisoformat(timestamps[0])
        if target_dt < first_dt:
            raise ValidationError(f"Timestamp {target_iso!r} раньше начала файла")
        return 0
    if position >= len(timestamps):
        return len(timestamps) - 1

    before_dt = datetime.fromisoformat(timestamps[position - 1])
    after_dt = datetime.fromisoformat(timestamps[position])
    if abs((target_dt - before_dt).total_seconds()) <= abs((after_dt - target_dt).total_seconds()):
        return position - 1
    return position


def _to_dto(result: DomainTransitionResult) -> TransitionResultDTO:
    """Конвертировать доменный результат в DTO.

    Args:
        result: Результат ``compute_transition``.

    Returns:
        :class:`TransitionResultDTO` для сериализации в JSON.
    """
    return TransitionResultDTO(
        M_s_kg=result.M_s_kg,
        M_g_kg=result.M_g_kg,
        P_ini_Pa=result.P_ini_Pa,
        P_fin_Pa=result.P_fin_Pa,
        T_ini_K=result.T_ini_K,
        T_fin_K=result.T_fin_K,
        delta_P_Pa=result.delta_P_Pa,
        delta_T_K=result.delta_T_K,
        density_solution_kg_m3=result.density_solution_kg_m3,
        molar_mass_gas_kg_mol=result.molar_mass_gas_kg_mol,
        molar_mass_solution_kg_mol=result.molar_mass_solution_kg_mol,
        V_s_m3=result.V_s_m3,
        V_g_m3=result.V_g_m3,
        delta_m_kg=result.delta_m_kg,
        K_coef=result.K_coef,
        m_h_kg=result.m_h_kg,
        K_g_percent=result.K_g_percent,
        K_s_percent=result.K_s_percent,
        warnings=list(result.warnings),
    )


#: Синглтон сервиса для FastAPI зависимости.
_DEFAULT_SERVICE: TransitionService | None = None


def get_transition_service() -> TransitionService:
    """Вернуть процесс-глобальный экземпляр ``TransitionService``.

    Returns:
        Ленивый синглтон сервиса.
    """
    global _DEFAULT_SERVICE
    if _DEFAULT_SERVICE is None:
        _DEFAULT_SERVICE = TransitionService()
    return _DEFAULT_SERVICE


# Заглушка, чтобы `NotFoundError` не «пропадал» из public surface при рефакторинге.
_ = NotFoundError


__all__ = [
    "TransitionService",
    "get_transition_service",
]
