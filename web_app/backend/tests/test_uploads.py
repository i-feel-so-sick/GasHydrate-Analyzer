"""Tests for bounded upload helpers shared by API endpoints."""

from __future__ import annotations

import tempfile
from io import BytesIO
from pathlib import Path

import pytest
from app.infrastructure.uploads import UploadTooLargeError
from app.infrastructure.uploads import UploadValidationError
from app.infrastructure.uploads import read_upload_limited
from app.infrastructure.uploads import validated_upload_suffix
from app.infrastructure.uploads import write_upload_to_temp
from fastapi import UploadFile


def _upload(content: bytes, filename: str = "dataset.csv") -> UploadFile:
    return UploadFile(file=BytesIO(content), filename=filename)


def test_validated_suffix_is_case_insensitive_and_rejects_unknown() -> None:
    supported = {".xlsx", ".csv"}

    assert validated_upload_suffix("DATA.CSV", supported_suffixes=supported) == ".csv"
    with pytest.raises(UploadValidationError, match="Неподдерживаемый"):
        validated_upload_suffix("payload.exe", supported_suffixes=supported)


def test_read_upload_accepts_exact_limit_and_rejects_next_byte() -> None:
    assert read_upload_limited(_upload(b"1234"), max_bytes=4) == b"1234"
    with pytest.raises(UploadTooLargeError, match="слишком большой"):
        read_upload_limited(_upload(b"12345"), max_bytes=4)


def test_temp_upload_removes_partial_file_after_limit_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    with pytest.raises(UploadTooLargeError):
        write_upload_to_temp(_upload(b"12345"), ".csv", max_bytes=4)

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("helper", [read_upload_limited, write_upload_to_temp])
def test_upload_helpers_reject_non_positive_limits(helper: object) -> None:
    upload = _upload(b"1")
    with pytest.raises(ValueError, match="положительным"):
        if helper is write_upload_to_temp:
            write_upload_to_temp(upload, ".csv", max_bytes=0)
        else:
            read_upload_limited(upload, max_bytes=0)
