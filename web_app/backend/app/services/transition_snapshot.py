"""Compact immutable data needed by the transition calculation.

``POST /api/installations/analyze`` already parses and normalizes the complete
table.  Keeping the entire :class:`ParsedDataset` in the upload cache would
retain every plotted channel (and all Python container overhead), while parsing
the same Excel file again in ``POST /api/transition`` is slow and can produce a
different result if parser settings drift between requests.

This module stores only three aligned primitive arrays:

* sorted timestamp keys as signed 64-bit microseconds;
* pressure in the parser's canonical ``0.1 bar`` unit;
* temperature in canonical degrees Celsius.

The arrays are frozen into ``bytes`` so callers cannot mutate a cached snapshot.
Lookup is an exact binary search; a marker is never silently snapped to a nearby
row.
"""

from __future__ import annotations

from array import array
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime
from datetime import timezone

from app.domain.channel import ChannelRole
from app.domain.errors import ValidationError
from app.services.parsing.parser import ParsedDataset
from app.services.parsing.parser import ParsedSeries

CANONICAL_PRESSURE_UNIT = "0.1 бар"
CANONICAL_TEMPERATURE_UNIT = "°C"

_MICROSECONDS_PER_SECOND = 1_000_000
_SECONDS_PER_DAY = 86_400
_EPOCH = datetime(1970, 1, 1)


@dataclass(frozen=True, slots=True)
class TransitionSample:
    """One exact row selected from a :class:`TransitionSnapshot`."""

    index: int
    pressure_sensor: float
    temperature_c: float


@dataclass(frozen=True, slots=True)
class TransitionSnapshot:
    """Immutable, compact P/T projection of an analyzed dataset.

    The byte fields contain native ``array('q')`` / ``array('d')`` payloads.
    They are decoded through read-only ``memoryview`` objects only for lookup,
    avoiding a second Python object per data point while the token is cached.
    """

    _timestamp_keys: bytes
    _pressure_values: bytes
    _temperature_values: bytes
    size: int
    timezone_aware: bool
    pressure_unit: str = CANONICAL_PRESSURE_UNIT
    temperature_unit: str = CANONICAL_TEMPERATURE_UNIT

    @property
    def byte_size(self) -> int:
        """Return the exact payload size retained by the cache."""
        return (
            len(self._timestamp_keys) + len(self._pressure_values) + len(self._temperature_values)
        )

    @classmethod
    def from_dataset(cls, dataset: ParsedDataset) -> "TransitionSnapshot":
        """Copy only normalized pressure, temperature and timestamp columns."""
        if dataset.size == 0:
            raise ValidationError("Датасет пуст, маркер не может быть привязан")

        pressure = dataset.get(ChannelRole.PRESSURE)
        if pressure is None:
            raise ValidationError("В файле отсутствует канал давления, расчёт §7 невозможен")
        temperature = _resolve_temperature_series(dataset)
        if temperature is None:
            raise ValidationError("В файле отсутствует канал температуры — расчёт §7 невозможен")
        _require_canonical_units(pressure, temperature)

        timestamp_keys = array("q")
        timezone_aware: bool | None = None
        for timestamp_iso in dataset.timestamps_iso:
            parsed = _parse_timestamp(timestamp_iso)
            current_aware = parsed.utcoffset() is not None
            if timezone_aware is None:
                timezone_aware = current_aware
            elif timezone_aware != current_aware:
                raise ValidationError(
                    "Временная ось смешивает timestamp-ы с часовым поясом и без него"
                )
            timestamp_keys.append(_datetime_key(parsed))

        if any(
            current <= previous for previous, current in zip(timestamp_keys, timestamp_keys[1:])
        ):
            raise ValidationError("Временная ось должна строго возрастать")

        pressure_values = array("d", pressure.values)
        temperature_values = array("d", temperature.values)
        if len(pressure_values) != dataset.size or len(temperature_values) != dataset.size:
            raise ValidationError("Длины каналов давления и температуры не совпадают")

        return cls(
            _timestamp_keys=timestamp_keys.tobytes(),
            _pressure_values=pressure_values.tobytes(),
            _temperature_values=temperature_values.tobytes(),
            size=dataset.size,
            timezone_aware=bool(timezone_aware),
        )

    def lookup(self, target_iso: str) -> TransitionSample:
        """Return the row at ``target_iso`` without nearest-neighbour fallback."""
        parsed = _parse_timestamp(target_iso)
        if (parsed.utcoffset() is not None) != self.timezone_aware:
            raise _missing_timestamp(target_iso)

        target_key = _datetime_key(parsed)
        keys = memoryview(self._timestamp_keys).cast("q")
        index = bisect_left(keys, target_key)
        if index >= self.size or keys[index] != target_key:
            raise _missing_timestamp(target_iso)

        pressures = memoryview(self._pressure_values).cast("d")
        temperatures = memoryview(self._temperature_values).cast("d")
        return TransitionSample(
            index=index,
            pressure_sensor=float(pressures[index]),
            temperature_c=float(temperatures[index]),
        )


def _resolve_temperature_series(dataset: ParsedDataset) -> ParsedSeries | None:
    """Use the same deterministic temperature priority as transition logic."""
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


def _require_canonical_units(
    pressure: ParsedSeries,
    temperature: ParsedSeries,
) -> None:
    if pressure.unit != CANONICAL_PRESSURE_UNIT:
        raise ValidationError(
            f"Давление должно быть нормализовано в '{CANONICAL_PRESSURE_UNIT}', "
            f"получено '{pressure.unit}'"
        )
    if temperature.unit != CANONICAL_TEMPERATURE_UNIT:
        raise ValidationError(
            f"Температура должна быть нормализована в '{CANONICAL_TEMPERATURE_UNIT}', "
            f"получено '{temperature.unit}'"
        )


def _parse_timestamp(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Неверный формат timestamp: {value!r}") from exc


def _datetime_key(value: datetime) -> int:
    if value.utcoffset() is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    delta = value - _EPOCH
    return (
        delta.days * _SECONDS_PER_DAY + delta.seconds
    ) * _MICROSECONDS_PER_SECOND + delta.microseconds


def _missing_timestamp(target_iso: str) -> ValidationError:
    return ValidationError(
        f"Timestamp {target_iso!r} отсутствует в проанализированном файле; "
        "выберите точку на текущем графике"
    )


__all__ = [
    "CANONICAL_PRESSURE_UNIT",
    "CANONICAL_TEMPERATURE_UNIT",
    "TransitionSample",
    "TransitionSnapshot",
]
