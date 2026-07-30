"""
Setup configuration manager for storing and loading equipment parameters.
Supports multiple user-defined configurations with PyInstaller compatibility.
"""

import json
import logging
import math
import os
import sys
import tempfile
import uuid
from copy import deepcopy
from dataclasses import asdict
from dataclasses import dataclass
from dataclasses import field
from dataclasses import fields
from pathlib import Path
from typing import Any
from typing import Dict
from typing import List
from typing import Optional

from visualize_app.utils.pressure_units import normalize_pressure_unit

logger = logging.getLogger(__name__)

# Default parsing configuration
DEFAULT_TIME_COLUMN = "Время"
DEFAULT_DATA_COLUMNS = [
    {"column": "Давление", "unit": "0.1 бар", "required": True},
    {"column": "ТемператураГаза", "unit": "°C", "required": True},
    {"column": "ТемператураЖидкости", "unit": "°C", "required": True},
    {"column": "ТемператураВКоробе", "unit": "°C", "required": True},
    {"column": "ТемператураВКомнате", "unit": "°C", "required": True},
]
UPDATABLE_SETUP_FIELDS = {
    "name",
    "description",
    "pressure_unit",
    "pressure_coefficient",
    "vessel_volume",
    "water_volume",
    "parameters",
    "time_column",
    "data_columns",
}


def _write_json_atomically(path: Path, data: Any) -> None:
    """Write JSON without exposing readers to a partially written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Optional[Path] = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
            json.dump(data, temp_file, ensure_ascii=False, indent=2)
            temp_file.write("\n")
            temp_file.flush()
            os.fsync(temp_file.fileno())

        assert temp_path is not None
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                logger.warning(
                    "Failed to remove temporary config file %s: %s",
                    temp_path,
                    cleanup_error,
                )


def get_default_data_columns() -> List[Dict[str, Any]]:
    """Return default data columns list."""
    return [dict(item) for item in DEFAULT_DATA_COLUMNS]


def normalize_time_column(value: Optional[str]) -> str:
    """Normalize time column name."""
    if value is None:
        return DEFAULT_TIME_COLUMN
    name = str(value).strip()
    # An empty persisted value makes every subsequent parse fail even though
    # the application has a well-defined default time column.
    return name or DEFAULT_TIME_COLUMN


def _normalize_required_flag(value: Any) -> bool:
    """Interpret persisted booleans without treating ``"false"`` as true."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"true", "1", "yes", "да"}:
            return True
        if normalized in {"false", "0", "no", "нет"}:
            return False
    logger.warning("Invalid required flag %r; treating the column as required", value)
    return True


def normalize_data_columns(columns: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Normalize data columns list."""
    if columns is None:
        return []
    if not isinstance(columns, list):
        logger.warning("Ignoring invalid data columns: expected a list")
        return []

    normalized: List[Dict[str, Any]] = []
    for item in columns:
        if not isinstance(item, dict):
            continue
        raw_column = item.get("column", "")
        if not isinstance(raw_column, str):
            logger.warning("Skipping data column with a non-string name")
            continue
        column = raw_column.strip()
        raw_unit = item.get("unit", "")
        unit = raw_unit.strip() if isinstance(raw_unit, str) else ""
        required = _normalize_required_flag(item.get("required", True))
        if not column:
            continue
        normalized.append({"column": column, "unit": unit, "required": required})

    return normalized


def parsing_schema_to_columns(
    schema: Optional[Dict[str, Dict[str, Any]]],
) -> tuple[str, List[Dict[str, Any]]]:
    """Convert legacy parsing schema to time column and data columns list."""
    if not schema:
        return DEFAULT_TIME_COLUMN, get_default_data_columns()
    if not isinstance(schema, dict):
        logger.warning("Ignoring invalid legacy parsing schema: expected an object")
        return DEFAULT_TIME_COLUMN, get_default_data_columns()

    time_config = schema.get("time", {})
    if not isinstance(time_config, dict):
        logger.warning("Ignoring invalid time entry in legacy parsing schema")
        time_config = {}
    time_column = normalize_time_column(time_config.get("column"))
    data_columns: List[Dict[str, Any]] = []
    for key, cfg in schema.items():
        if key == "time":
            continue
        if not isinstance(cfg, dict):
            logger.warning("Ignoring invalid %s entry in legacy parsing schema", key)
            continue
        raw_column = cfg.get("column", "")
        if not isinstance(raw_column, str):
            logger.warning("Ignoring legacy schema entry %s with invalid column", key)
            continue
        column = raw_column.strip()
        if not column:
            continue
        raw_unit = cfg.get("unit", "")
        unit = raw_unit.strip() if isinstance(raw_unit, str) else ""
        required = _normalize_required_flag(cfg.get("required", True))
        data_columns.append({"column": column, "unit": unit, "required": required})

    if not data_columns:
        data_columns = get_default_data_columns()

    return time_column, data_columns


def get_app_data_dir() -> Path:
    """
    Get application data directory.
    Works with both normal Python and PyInstaller frozen executables.
    """
    # For PyInstaller: use user's home directory for data persistence
    # This ensures data survives between app updates and works in all modes
    if sys.platform == "win32":
        # Windows: %APPDATA%/ThermoViz
        base = Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        # macOS: ~/Library/Application Support/ThermoViz
        base = Path.home() / "Library" / "Application Support"
    else:
        # Linux: ~/.local/share/ThermoViz
        base = Path.home() / ".local" / "share"

    app_dir = base / "ThermoViz"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


@dataclass
class SetupConfig:
    """Single experimental setup configuration."""

    id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    name: str = ""
    description: str = ""
    pressure_unit: str = "0.1 бар"  # 0.1 бар, кПа, МПа, бар, атм
    pressure_coefficient: float = (
        1.0  # Коэффициент масштабирования давления (умножается на сырые значения)
    )
    vessel_volume: float = 0.0  # литры
    water_volume: float = 0.0  # литры
    parameters: Dict[str, Any] = field(default_factory=dict)
    time_column: str = field(default_factory=lambda: DEFAULT_TIME_COLUMN)
    data_columns: List[Dict[str, Any]] = field(default_factory=get_default_data_columns)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SetupConfig":
        """Create from dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Setup configuration must be a JSON object")

        if "parsing_schema" in data and ("time_column" not in data and "data_columns" not in data):
            time_column, data_columns = parsing_schema_to_columns(data.get("parsing_schema"))
        else:
            time_column = normalize_time_column(data.get("time_column"))
            data_columns = normalize_data_columns(data.get("data_columns"))

        if not data_columns:
            data_columns = get_default_data_columns()

        # Filter to only known fields to avoid TypeError on unexpected keys
        known_fields = {f.name for f in fields(cls)}
        filtered = {k: v for k, v in data.items() if k in known_fields}

        setup_id = filtered.get("id")
        if setup_id is not None:
            if isinstance(setup_id, (str, int)) and not isinstance(setup_id, bool):
                filtered["id"] = str(setup_id).strip()
            else:
                filtered.pop("id", None)

        string_defaults = {
            "name": "",
            "description": "",
            "pressure_unit": "0.1 бар",
        }
        for field_name, default in string_defaults.items():
            value = filtered.get(field_name)
            if value is None:
                filtered[field_name] = default
            elif not isinstance(value, str):
                filtered[field_name] = str(value)

        parameters = filtered.get("parameters")
        if parameters is not None and not isinstance(parameters, dict):
            logger.warning("Ignoring invalid setup parameters: expected an object")
            filtered["parameters"] = {}

        numeric_defaults = {
            "pressure_coefficient": 1.0,
            "vessel_volume": 0.0,
            "water_volume": 0.0,
        }
        for field_name, default in numeric_defaults.items():
            if field_name not in filtered:
                continue
            value = filtered[field_name]
            try:
                if isinstance(value, bool):
                    raise ValueError
                normalized_value = float(str(value).strip().replace(",", "."))
                if not math.isfinite(normalized_value):
                    raise ValueError
            except (TypeError, ValueError):
                logger.warning(
                    "Invalid %s in a saved setup; using %s",
                    field_name,
                    default,
                )
                filtered[field_name] = default
            else:
                filtered[field_name] = normalized_value

        # Versions affected by the old create_setup bug stored the user-entered
        # coefficient inside ``parameters`` while leaving the real dataclass
        # field at its default 1.0. Migrate those persisted configurations.
        parameters = filtered.get("parameters")
        if isinstance(parameters, dict) and "pressure_coefficient" in parameters:
            try:
                legacy_coefficient = float(parameters["pressure_coefficient"])
                stored_coefficient = float(filtered.get("pressure_coefficient", 1.0))
            except (TypeError, ValueError) as error:
                logger.warning("Cannot migrate legacy pressure coefficient: %s", error)
            else:
                if (
                    stored_coefficient == 1.0
                    and math.isfinite(legacy_coefficient)
                    and legacy_coefficient > 0
                ):
                    filtered["pressure_coefficient"] = legacy_coefficient
                    filtered["parameters"] = dict(parameters)
                    filtered["parameters"].pop("pressure_coefficient", None)

        filtered["time_column"] = time_column
        filtered["data_columns"] = data_columns
        return cls(**filtered)

    def is_configured(self) -> bool:
        """Check if setup has valid configuration."""
        if any(
            isinstance(value, bool)
            for value in (
                self.vessel_volume,
                self.water_volume,
                self.pressure_coefficient,
            )
        ):
            return False
        try:
            vessel_volume = float(self.vessel_volume)
            water_volume = float(self.water_volume)
            pressure_coefficient = float(self.pressure_coefficient)
        except (TypeError, ValueError):
            return False
        time_column = self.time_column.strip() if isinstance(self.time_column, str) else ""
        normalized_columns = normalize_data_columns(self.data_columns)
        column_names = [item["column"] for item in normalized_columns]
        pressure_column_units_are_valid = all(
            not (
                ("давлен" in item["column"].casefold() or "pressure" in item["column"].casefold())
                and item["unit"]
                and not normalize_pressure_unit(item["unit"])
            )
            for item in normalized_columns
        )
        schema_is_valid = (
            bool(time_column)
            and bool(column_names)
            and len(column_names) == len(set(column_names))
            and time_column not in column_names
            and pressure_column_units_are_valid
        )
        return (
            isinstance(self.name, str)
            and bool(self.name.strip())
            and math.isfinite(vessel_volume)
            and math.isfinite(water_volume)
            and math.isfinite(pressure_coefficient)
            and 0 < water_volume < vessel_volume
            and pressure_coefficient > 0
            and bool(normalize_pressure_unit(self.pressure_unit))
            and schema_is_valid
        )

    def get_gas_volume(self) -> float:
        """Calculate gas volume."""
        try:
            return max(0.0, float(self.vessel_volume) - float(self.water_volume))
        except (TypeError, ValueError):
            return 0.0


class SetupConfigManager:
    """
    Manager for multiple setup configurations with persistence.

    Stores configurations in user's app data directory for PyInstaller compatibility.
    """

    def __init__(self):
        """Initialize config manager."""
        self._temporary_config_dir: Optional[tempfile.TemporaryDirectory] = None
        try:
            self.config_dir = get_app_data_dir()
        except OSError as error:
            # A read-only/corrupt user profile must not prevent the analyzer
            # from starting. Config changes remain usable for this process,
            # although they cannot survive an application restart.
            self._temporary_config_dir = tempfile.TemporaryDirectory(prefix="ThermoViz_config_")
            self.config_dir = Path(self._temporary_config_dir.name)
            logger.warning(
                "Cannot access the persistent setup directory; using %s for this session: %s",
                self.config_dir,
                error,
            )
        self.config_file = self.config_dir / "setups.json"
        self._setups: Dict[str, SetupConfig] = {}
        self._current_setup_id: Optional[str] = None
        self._load()

    def _load(self):
        """Load configurations from file."""
        self._setups = {}
        self._current_setup_id = None

        if not self.config_file.exists():
            logger.info("No saved configurations found")
            return

        try:
            with self.config_file.open("r", encoding="utf-8") as config_stream:
                data = json.load(config_stream)
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            logger.warning("Failed to load setup configs from %s: %s", self.config_file, error)
            return

        if not isinstance(data, dict):
            logger.warning("Ignoring setup config file: top-level JSON value must be an object")
            return

        setups_data = data.get("setups", [])
        if not isinstance(setups_data, list):
            logger.warning("Ignoring invalid 'setups' value: expected a list")
            setups_data = []

        for index, setup_data in enumerate(setups_data):
            if not isinstance(setup_data, dict):
                logger.warning("Skipping setup at index %d: expected an object", index)
                continue
            try:
                setup = SetupConfig.from_dict(setup_data)
            except (TypeError, ValueError, AttributeError) as error:
                logger.warning("Skipping invalid setup at index %d: %s", index, error)
                continue

            if not setup.id:
                setup.id = str(uuid.uuid4())[:8]
                logger.warning("Generated a new ID for setup at index %d", index)
            elif setup.id in self._setups:
                old_id = setup.id
                setup.id = str(uuid.uuid4())[:8]
                logger.warning(
                    "Duplicate setup ID %s at index %d; preserved entry under ID %s",
                    old_id,
                    index,
                    setup.id,
                )
            self._setups[setup.id] = setup

        current_setup_id = data.get("current_setup_id")
        if current_setup_id is not None and not isinstance(current_setup_id, str):
            if isinstance(current_setup_id, int) and not isinstance(current_setup_id, bool):
                current_setup_id = str(current_setup_id)
            else:
                logger.warning("Ignoring invalid current setup ID")
                current_setup_id = None

        if isinstance(current_setup_id, str):
            current_setup_id = current_setup_id.strip()

        if current_setup_id and current_setup_id in self._setups:
            self._current_setup_id = current_setup_id
        elif current_setup_id:
            logger.warning(
                "Current setup %s is not present in the loaded configurations",
                current_setup_id,
            )

        # Older or partially damaged files may contain valid setups without a
        # usable current_setup_id.  The sidebar already displays the first
        # setup in that situation, so keep the manager state in sync with what
        # the user sees and persist the repair when possible.
        if self._current_setup_id is None and self._setups:
            self._current_setup_id = next(
                (setup_id for setup_id, setup in self._setups.items() if setup.is_configured()),
                next(iter(self._setups)),
            )
            logger.warning(
                "No valid current setup was stored; selected %s",
                self._current_setup_id,
            )
            try:
                self._save()
            except OSError:
                # Loading must remain possible from a read-only or temporarily
                # unavailable user-data directory.  A later explicit mutation
                # will report the persistence error to the UI.
                logger.warning("Could not persist the repaired current setup")

        logger.info("Loaded %d setup configurations", len(self._setups))

    def _save(self) -> None:
        """Save configurations to file or raise a user-facing I/O error."""
        try:
            data = {
                "setups": [setup.to_dict() for setup in self._setups.values()],
                "current_setup_id": self._current_setup_id,
            }
            _write_json_atomically(self.config_file, data)
            logger.info("Setup configurations saved")
        except Exception as error:
            logger.exception("Failed to save setup configs to %s", self.config_file)
            raise OSError(
                "Не удалось сохранить настройки установки. "
                "Проверьте доступ к папке данных приложения."
            ) from error

    def has_setups(self) -> bool:
        """Check if any setups are configured."""
        return len(self._setups) > 0

    def get_all_setups(self) -> List[SetupConfig]:
        """Get all configured setups."""
        return list(self._setups.values())

    def get_setup_names(self) -> List[str]:
        """Get list of setup names."""
        return [setup.name for setup in self._setups.values()]

    def get_setup_by_id(self, setup_id: str) -> Optional[SetupConfig]:
        """Get setup by ID."""
        return self._setups.get(setup_id)

    def get_setup_by_name(self, name: str) -> Optional[SetupConfig]:
        """Get setup by name."""
        for setup in self._setups.values():
            if setup.name == name:
                return setup
        return None

    def get_current_setup(self) -> Optional[SetupConfig]:
        """Get currently selected setup."""
        if self._current_setup_id:
            return self._setups.get(self._current_setup_id)
        return None

    def set_current_setup(self, setup_id: str) -> bool:
        """Set current setup by ID, rolling back if persistence fails."""
        if setup_id not in self._setups:
            return False
        if setup_id == self._current_setup_id:
            return True

        previous_setup_id = self._current_setup_id
        self._current_setup_id = setup_id
        try:
            self._save()
        except OSError:
            self._current_setup_id = previous_setup_id
            return False

        logger.info(f"Current setup set to: {self._setups[setup_id].name}")
        return True

    def set_current_setup_by_name(self, name: str) -> bool:
        """Set current setup by name and report whether it succeeded."""
        setup = self.get_setup_by_name(name)
        if setup is None:
            return False
        return self.set_current_setup(setup.id)

    def add_setup(self, setup: SetupConfig) -> str:
        """
        Add new setup configuration.

        Returns:
            The ID of the added setup.
        """
        previous_setups = dict(self._setups)
        previous_current_id = self._current_setup_id
        original_setup_id = setup.id

        # Ensure unique ID
        if not setup.id or setup.id in self._setups:
            setup.id = str(uuid.uuid4())[:8]

        self._setups[setup.id] = setup

        # Set as current if it's the first one
        if len(self._setups) == 1:
            self._current_setup_id = setup.id

        try:
            self._save()
        except OSError:
            self._setups = previous_setups
            self._current_setup_id = previous_current_id
            setup.id = original_setup_id
            raise
        logger.info(f"Added setup: {setup.name} (ID: {setup.id})")
        return setup.id

    def update_setup(self, setup_id: str, **kwargs) -> bool:
        """
        Update existing setup configuration.

        Args:
            setup_id: ID of setup to update
            **kwargs: Fields to update

        Returns:
            True if update successful, False otherwise.
        """
        if setup_id not in self._setups:
            return False

        setup = self._setups[setup_id]
        previous_setup = deepcopy(setup)
        for key, value in kwargs.items():
            if key not in UPDATABLE_SETUP_FIELDS:
                logger.warning("Ignoring unsupported setup field update: %s", key)
                continue
            if key == "time_column":
                value = normalize_time_column(value)
            if key == "data_columns":
                value = normalize_data_columns(value)  # type: ignore[arg-type]
            setattr(setup, key, value)

        try:
            self._save()
        except OSError:
            for config_field in fields(SetupConfig):
                setattr(
                    setup,
                    config_field.name,
                    deepcopy(getattr(previous_setup, config_field.name)),
                )
            raise
        logger.info(f"Updated setup: {setup.name}")
        return True

    def delete_setup(self, setup_id: str) -> bool:
        """
        Delete setup configuration.

        Args:
            setup_id: ID of setup to delete

        Returns:
            True if deletion successful, False otherwise.
        """
        if setup_id not in self._setups:
            return False

        previous_setups = dict(self._setups)
        previous_current_id = self._current_setup_id
        setup_name = self._setups[setup_id].name
        del self._setups[setup_id]

        # Update current setup if deleted
        if self._current_setup_id == setup_id:
            if self._setups:
                self._current_setup_id = list(self._setups.keys())[0]
            else:
                self._current_setup_id = None

        try:
            self._save()
        except OSError:
            self._setups = previous_setups
            self._current_setup_id = previous_current_id
            raise
        logger.info(f"Deleted setup: {setup_name}")
        return True

    def create_setup(
        self,
        name: str,
        description: str = "",
        pressure_unit: str = "0.1 бар",
        pressure_coefficient: float = 1.0,
        vessel_volume: float = 0.0,
        water_volume: float = 0.0,
        time_column: Optional[str] = None,
        data_columns: Optional[List[Dict[str, Any]]] = None,
        **extra_params,
    ) -> SetupConfig:
        """
        Create and add a new setup configuration.

        Returns:
            The created SetupConfig object.
        """
        setup = SetupConfig(
            name=name,
            description=description,
            pressure_unit=pressure_unit,
            pressure_coefficient=pressure_coefficient,
            vessel_volume=vessel_volume,
            water_volume=water_volume,
            parameters=extra_params,
            time_column=normalize_time_column(time_column),
            data_columns=normalize_data_columns(data_columns) or get_default_data_columns(),
        )
        self.add_setup(setup)
        return setup

    # Legacy compatibility methods
    def get_parameters(self) -> Optional[SetupConfig]:
        """
        Legacy method: Get current setup parameters.
        Returns current setup or None if no setups exist.
        """
        return self.get_current_setup()

    def is_configured(self) -> bool:
        """
        Legacy method: Check if current setup is configured.
        """
        current = self.get_current_setup()
        return current is not None and current.is_configured()
