"""Bounded, synchronous helpers for uploaded experiment files.

FastAPI executes regular ``def`` endpoints in its worker thread pool.  These
helpers therefore use ``UploadFile.file`` directly and avoid both unbounded
``await file.read()`` calls and blocking pandas/openpyxl work on the event loop.
"""

from __future__ import annotations

import tempfile
from collections.abc import Collection
from pathlib import Path
from typing import Final

from fastapi import UploadFile

MAX_UPLOAD_BYTES: Final[int] = 50 * 1024 * 1024
UPLOAD_CHUNK_BYTES: Final[int] = 1024 * 1024
MAX_DISPLAY_FILENAME_STEM_LENGTH: Final[int] = 200


class UploadValidationError(ValueError):
    """The uploaded file is empty, too large, or has an unsupported suffix."""


class UploadTooLargeError(UploadValidationError):
    """The uploaded file exceeded the configured hard limit."""


def safe_display_filename(filename: str | None, suffix: str) -> str:
    """Return a bounded display name without trusting client-side paths.

    The parser suffix has already been validated separately.  Rebuilding the
    name from a printable basename prevents filesystem paths, control
    characters and an attacker-controlled extension from leaking into API
    responses or logs.
    """
    normalized_suffix = suffix.strip().lower()
    if not normalized_suffix.startswith(".") or any(
        separator in normalized_suffix for separator in ("/", "\\")
    ):
        raise ValueError("suffix должен быть безопасным расширением файла")

    basename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    basename = "".join(character for character in basename if character.isprintable()).strip()
    if basename.lower().endswith(normalized_suffix):
        basename = basename[: -len(normalized_suffix)].strip()
    stem = basename[:MAX_DISPLAY_FILENAME_STEM_LENGTH].strip() or "dataset"
    return f"{stem}{normalized_suffix}"


def validated_upload_suffix(
    filename: str | None,
    *,
    supported_suffixes: Collection[str],
    default_suffix: str = ".xlsx",
) -> str:
    """Return a normalized supported suffix without trusting the client name."""

    suffix = Path(filename or f"dataset{default_suffix}").suffix.lower() or default_suffix
    normalized_supported = {item.lower() for item in supported_suffixes}
    if suffix not in normalized_supported:
        supported = ", ".join(sorted(normalized_supported))
        raise UploadValidationError(
            f"Неподдерживаемый формат файла '{suffix}'. Поддерживаются: {supported}"
        )
    return suffix


def read_upload_limited(
    upload: UploadFile,
    *,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> bytes:
    """Read an upload with a hard size limit."""

    if max_bytes <= 0:
        raise ValueError("max_bytes должен быть положительным")

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = upload.file.read(min(UPLOAD_CHUNK_BYTES, max_bytes - total + 1))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise UploadTooLargeError(
                f"Файл слишком большой: допустимо не более {max_bytes // (1024 * 1024)} МБ"
            )
        chunks.append(chunk)

    if total == 0:
        raise UploadValidationError("Файл пустой")
    return b"".join(chunks)


def write_upload_to_temp(
    upload: UploadFile,
    suffix: str,
    *,
    max_bytes: int = MAX_UPLOAD_BYTES,
) -> Path:
    """Stream an upload to a temporary file, deleting partial files on error."""

    if max_bytes <= 0:
        raise ValueError("max_bytes должен быть положительным")

    path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            path = Path(handle.name)
            total = 0
            while True:
                chunk = upload.file.read(min(UPLOAD_CHUNK_BYTES, max_bytes - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLargeError(
                        f"Файл слишком большой: допустимо не более {max_bytes // (1024 * 1024)} МБ"
                    )
                handle.write(chunk)
        if total == 0:
            raise UploadValidationError("Файл пустой")
        return path
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


__all__ = [
    "MAX_DISPLAY_FILENAME_STEM_LENGTH",
    "MAX_UPLOAD_BYTES",
    "UploadTooLargeError",
    "UploadValidationError",
    "read_upload_limited",
    "safe_display_filename",
    "validated_upload_suffix",
    "write_upload_to_temp",
]
