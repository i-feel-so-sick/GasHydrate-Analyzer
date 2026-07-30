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

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from app.domain.channel import ChannelRole
from app.domain.errors import NotFoundError
from app.domain.errors import ValidationError
from app.domain.gas import resolve_gas
from app.domain.installation import Installation
from app.domain.installation import resolve_installation
from app.domain.method import MethodKey
from app.domain.method import MethodStatus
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
from app.services.parsing.parser import ParsedSeries
from app.services.transition_snapshot import TransitionSnapshot

T = TypeVar("T")


@dataclass(frozen=True)
class _MarkerValues:
    """Значения давления и температуры, найденные в точке маркера."""

    index: int
    pressure_sensor: float
    temperature_c: float


class TransitionService:
    """Связующий слой между DTO расчёта и доменной функцией.

    Attributes:
        parser: Парсер файлов; по умолчанию ``ExcelDataParser``.
    """

    def __init__(self, *, parser: DataParser | None = None) -> None:
        self._parser: DataParser = parser or ExcelDataParser()

    def compute(
        self,
        *,
        request: TransitionRequest,
        file_path: Path,
        file_metadata: dict[str, str] | None = None,
        expected_installation_key: str | None = None,
        snapshot: TransitionSnapshot | None = None,
    ) -> TransitionResultDTO:
        """Выполнить расчёт §7 по загруженному файлу и параметрам.

        Args:
            request: DTO с конфигурацией эксперимента и двумя маркерами.
            file_path: Путь к исходному файлу, ранее закэшированному по
                ``file_token``.
            expected_installation_key: Установка, с которой токен был связан
                при анализе файла. Не позволяет переиспользовать токен с другим
                профилем каналов.
            snapshot: Компактная P/T-проекция, созданная тем же анализом.
                Для токенов, выданных до введения snapshot-а, допустим ``None``:
                тогда файл разбирается по старому пути.

        Returns:
            :class:`TransitionResultDTO` с результатом §7.3–§7.16.

        Raises:
            NotFoundError: Неизвестные ключи установки/газа/электролита.
            ValidationError: Пропущены обязательные параметры (массы, объём,
                $N$) или точки маркеров не находятся в файле.
        """
        config = request.config
        installation_key = str(_require(config.installation, "installation"))
        if expected_installation_key is not None and installation_key != expected_installation_key:
            raise ValidationError(
                f"Файл был проанализирован для установки '{expected_installation_key}', "
                f"а расчёт запрошен для '{installation_key}'. Постройте графики заново."
            )
        gas_key = str(_require(config.gas, "gas"))
        method_key = str(_require(config.method, "method"))

        installation = resolve_installation(installation_key)
        _validate_method(installation, method_key)
        gas = resolve_gas(gas_key, fraction_a=config.gas_fraction_a)
        solution = resolve_solution(
            config.electrolyte, mass_fraction=config.electrolyte_mass_fraction
        )

        reactor_volume = _require(config.reactor_volume_m3, "reactor_volume_m3")
        stoichiometric_number = _require(config.stoichiometric_number, "stoichiometric_number")
        m_s_g = _require(config.m_s_g, "m_s_g")
        m_g_g = _require(config.m_g_g, "m_g_g")

        if snapshot is None:
            metadata = file_metadata or {}
            dataset = self._parser.parse(
                file_path,
                profile=installation.channel_profile(),
                column_overrides=_column_overrides_from_metadata(metadata),
                time_column=metadata.get("time_column") or None,
                unit_overrides=_unit_overrides_from_metadata(metadata),
            )
            initial = _resolve_marker(dataset, request.marker_initial)
            final = _resolve_marker(dataset, request.marker_final)
        else:
            initial = snapshot.lookup(request.marker_initial.timestamp_iso)
            final = snapshot.lookup(request.marker_final.timestamp_iso)
        if final.index <= initial.index:
            raise ValidationError("Маркер конца должен быть позже маркера начала")

        inputs = TransitionInputs(
            gas=gas,
            solution=solution,
            reactor_volume_m3=reactor_volume,
            stoichiometric_number=stoichiometric_number,
            m_s_g=m_s_g,
            m_g_g=m_g_g,
            P_ini_sensor=initial.pressure_sensor,
            T_ini_C=initial.temperature_c,
            P_fin_sensor=final.pressure_sensor,
            T_fin_C=final.temperature_c,
        )

        domain_result = compute_transition(inputs)
        return _to_dto(domain_result)


def _require(value: T | None, field_name: str) -> T:
    """Убедиться, что обязательное поле ``TransitionRequest`` не пустое."""
    if value is None:
        raise ValidationError(f"Для расчёта §7 нужно заполнить поле '{field_name}'")
    return value


def _validate_method(installation: Installation, method_key: str) -> None:
    """Проверить, что выбранная методика поддержана и реализована для установки."""
    try:
        parsed_method = MethodKey(method_key)
    except ValueError as exc:
        raise ValidationError(f"Методика '{method_key}' не зарегистрирована") from exc

    available = {method.key: method for method in installation.available_methods()}
    method = available.get(parsed_method)
    if method is None:
        raise ValidationError(f"Методика '{method_key}' недоступна для выбранной установки")
    if parsed_method != MethodKey.GAS_LIQUID_TRANSITION:
        raise ValidationError(
            "Расчёт §7 доступен только для методики "
            "'Измерение газа и жидкости, перешедшего в гидрат'"
        )
    if method.status != MethodStatus.ACTIVE:
        raise ValidationError(f"Методика '{method.label}' ещё не реализована")


def _column_overrides_from_metadata(
    metadata: dict[str, str],
) -> dict[ChannelRole, str] | None:
    """Восстановить роль → колонка из metadata файла, сохранённой при анализе."""
    return _role_overrides_from_metadata(
        metadata,
        metadata_key="column_overrides_json",
        description="маппинг каналов",
    )


def _unit_overrides_from_metadata(
    metadata: dict[str, str],
) -> dict[ChannelRole, str] | None:
    """Восстановить роль → исходная единица из metadata анализа."""
    return _role_overrides_from_metadata(
        metadata,
        metadata_key="unit_overrides_json",
        description="маппинг единиц",
    )


def _role_overrides_from_metadata(
    metadata: dict[str, str],
    *,
    metadata_key: str,
    description: str,
) -> dict[ChannelRole, str] | None:
    raw_json = metadata.get(metadata_key)
    if not raw_json:
        return None
    try:
        raw = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Некорректный сохранённый {description}") from exc
    if not isinstance(raw, dict):
        raise ValidationError(f"Сохранённый {description} должен быть объектом")

    parsed: dict[ChannelRole, str] = {}
    for key, value in raw.items():
        if not value:
            continue
        try:
            role = ChannelRole(str(key))
        except ValueError as exc:
            raise ValidationError(
                f"Неизвестная роль канала в сохранённом {description}: '{key}'"
            ) from exc
        parsed[role] = str(value)
    return parsed or None


def _resolve_marker(dataset: ParsedDataset, marker: MarkerPointPayload) -> _MarkerValues:
    """Найти точную строку файла по маркеру и вернуть $P$, $T$.

    Стратегия: пользователь передаёт ISO-timestamp точки, выбранной кликом на
    графике. Благодаря тому, что :class:`ParsedDataset` возвращает
    синхронизированные ``timestamps_iso``/``hours``/``series``, мы
    детерминированно находим нужную строку и читаем давление/температуру прямо
    из файла — это устойчиво к тому, что клиент может прислать неточный y.

    Args:
        dataset: Датасет, прочитанный под профиль установки.
        marker: Маркер с ``timestamp_iso`` (обязательно).

    Returns:
        Значения давления в единицах датчика (0.1 бар) и температуры в °C
        из соответствующей строки.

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

    temperature_series = _resolve_temperature_series(dataset)
    if temperature_series is None:
        raise ValidationError("В файле отсутствует канал температуры — расчёт §7 невозможен")

    return _MarkerValues(
        index=index,
        pressure_sensor=float(pressure_series.values[index]),
        temperature_c=float(temperature_series.values[index]),
    )


def _resolve_temperature_series(dataset: ParsedDataset) -> ParsedSeries | None:
    """Выбрать температурный канал для §7.

    Для Автоклава/Малой установки/Бочки приоритет у температуры газа, затем
    жидкости. Для Смотрового окна, где по ТЗ есть шесть термопар без роли
    gas/liquid, берём первую доступную термопару.
    """
    for role in (
        ChannelRole.GAS_TEMPERATURE,
        ChannelRole.LIQUID_TEMPERATURE,
        ChannelRole.TEMPERATURE_1,
        ChannelRole.TEMPERATURE_2,
        ChannelRole.TEMPERATURE_3,
        ChannelRole.TEMPERATURE_4,
        ChannelRole.TEMPERATURE_5,
        ChannelRole.TEMPERATURE_6,
    ):
        series = dataset.get(role)
        if series is not None:
            return series
    return None


def _index_of_timestamp(timestamps: tuple[str, ...], target_iso: str) -> int:
    """Найти точный индекс timestamp-а из проанализированного файла.

    Маркер должен содержать значение из ``timestamps_iso`` ответа анализа.
    Приближённое сопоставление опасно: устаревший или ошибочный маркер иначе
    незаметно выбирает другую строку и меняет физический расчёт.

    Args:
        timestamps: Упорядоченный кортеж ISO-timestamp-ов из файла.
        target_iso: Искомый timestamp.

    Returns:
        Индекс строки.

    Raises:
        ValidationError: Если timestamp имеет неверный формат или отсутствует.
    """
    try:
        return timestamps.index(target_iso)
    except ValueError:
        pass

    try:
        datetime.fromisoformat(target_iso)
    except ValueError as exc:
        raise ValidationError(f"Неверный формат timestamp: {target_iso!r}") from exc
    raise ValidationError(
        f"Timestamp {target_iso!r} отсутствует в проанализированном файле; "
        "выберите точку на текущем графике"
    )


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
