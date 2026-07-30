"""
File history manager for tracking recently opened files.
"""

import json
import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any
from typing import List

from visualize_app.utils.setup_config import get_app_data_dir

logger = logging.getLogger(__name__)


def _write_json_atomically(path: Path, data: Any) -> None:
    """Write JSON through a temporary file in the destination directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None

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
                    "Failed to remove temporary history file %s: %s",
                    temp_path,
                    cleanup_error,
                )


class FileHistory:
    """Manages history of recently opened files."""

    def __init__(self, max_items: int = 10):
        if isinstance(max_items, bool) or not isinstance(max_items, int):
            logger.warning("Invalid max_items=%r; using 10", max_items)
            max_items = 10
        elif max_items < 0:
            logger.warning("Negative max_items=%d; using 0", max_items)
            max_items = 0

        self.max_items = max_items
        self.history_file = get_app_data_dir() / "history.json"
        self._history: List[dict] = []
        self._load()

    def _load(self):
        """Load history from file."""
        if not self.history_file.exists():
            self._history = []
            return

        try:
            with self.history_file.open("r", encoding="utf-8") as history_stream:
                raw_history = json.load(history_stream)
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            logger.warning("Failed to load file history from %s: %s", self.history_file, error)
            self._history = []
            return

        if not isinstance(raw_history, list):
            logger.warning("Ignoring file history: top-level JSON value must be a list")
            self._history = []
            return

        normalized_history: List[dict] = []
        seen_paths: set[str] = set()
        for index, item in enumerate(raw_history):
            normalized = self._normalize_history_item(item, index)
            if normalized is None:
                continue
            path = normalized["path"]
            if path in seen_paths:
                logger.warning("Skipping duplicate history path at index %d: %s", index, path)
                continue
            seen_paths.add(path)
            normalized_history.append(normalized)

        self._history = normalized_history[: self.max_items]

    @staticmethod
    def _normalize_history_item(item: Any, index: int) -> dict | None:
        """Validate one persisted history item while retaining usable metadata."""
        if not isinstance(item, dict):
            logger.warning("Skipping history item at index %d: expected an object", index)
            return None

        path = item.get("path")
        if not isinstance(path, str) or not path.strip() or "\x00" in path:
            logger.warning("Skipping history item at index %d: invalid path", index)
            return None
        path = path.strip()

        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            name = Path(path).name
        else:
            name = name.strip()

        timestamp = item.get("timestamp")
        if not isinstance(timestamp, str) or not timestamp.strip():
            logger.warning("History item at index %d has no valid timestamp", index)
            timestamp = ""
        else:
            timestamp = timestamp.strip()
            try:
                datetime.fromisoformat(timestamp)
            except ValueError:
                logger.warning("History item at index %d has a malformed timestamp", index)
                timestamp = ""

        return {"path": path, "name": name, "timestamp": timestamp}

    def _save(self):
        """Save history to file."""
        try:
            _write_json_atomically(self.history_file, self._history)
        except Exception:
            logger.exception("Failed to save file history to %s", self.history_file)

    def add(self, file_path: str):
        """Add file to history."""
        if not isinstance(file_path, str) or not file_path.strip() or "\x00" in file_path:
            logger.error("Cannot add invalid path to file history: %r", file_path)
            return

        try:
            file_path = str(Path(file_path.strip()).absolute())
        except OSError as error:
            logger.error("Cannot normalize history path %r: %s", file_path, error)
            return

        # Remove if already exists
        self._history = [item for item in self._history if item.get("path") != file_path]

        # Add to beginning
        self._history.insert(
            0,
            {
                "path": file_path,
                "name": Path(file_path).name,
                "timestamp": datetime.now().isoformat(),
            },
        )

        # Keep only max_items
        self._history = self._history[: self.max_items]

        self._save()

    def get_recent(self, limit: int | None = None) -> List[dict]:
        """Get recent files."""
        if limit is None:
            limit = self.max_items
        elif isinstance(limit, bool) or not isinstance(limit, int):
            logger.warning("Invalid history limit=%r; using max_items=%d", limit, self.max_items)
            limit = self.max_items
        elif limit < 0:
            logger.warning("Negative history limit=%d; using 0", limit)
            limit = 0

        # Filter out non-existing files
        valid_history = []
        for item in self._history:
            try:
                if Path(item["path"]).exists():
                    valid_history.append(item)
            except OSError as error:
                logger.warning("Cannot inspect history path %r: %s", item.get("path"), error)

        # Update if some files were removed
        if len(valid_history) != len(self._history):
            self._history = valid_history
            self._save()

        return self._history[:limit]

    def clear(self):
        """Clear all history."""
        self._history = []
        self._save()
