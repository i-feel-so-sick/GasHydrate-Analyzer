"""Регрессии потокобезопасного кэша загруженных файлов."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.infrastructure.file_cache import FileCache
from app.infrastructure.file_cache import FileCacheError


def test_checkout_keeps_forgotten_file_alive_until_reader_finishes(tmp_path: Path) -> None:
    cache = FileCache(storage_dir=tmp_path, max_entries=1)
    first_token = cache.put(b"first", original_name="first.xlsx")

    with cache.checkout(first_token) as first:
        first_path = first.path
        cache.forget(first_token)

        assert first_path.read_bytes() == b"first"
        with pytest.raises(FileCacheError):
            cache.get(first_token)

    assert not first_path.exists()


def test_put_and_checkout_never_evicts_token_during_initial_analysis(tmp_path: Path) -> None:
    cache = FileCache(storage_dir=tmp_path, max_entries=1)

    with cache.put_and_checkout(b"first", original_name="first.csv") as (first_token, first):
        with cache.put_and_checkout(b"second", original_name="second.csv") as (
            second_token,
            second,
        ):
            assert first.path.exists()
            assert second.path.exists()
            assert cache.get(first_token).path == first.path
            assert cache.get(second_token).path == second.path

    # The temporary overflow is repaired on the next insertion; active files
    # were never removed while their analysis was running.
    third_token = cache.put(b"third", original_name="third.csv")
    assert cache.get(third_token).path.exists()
    with pytest.raises(FileCacheError):
        cache.get(first_token)
    with pytest.raises(FileCacheError):
        cache.get(second_token)


def test_cache_sanitizes_untrusted_suffix_and_file_permissions(tmp_path: Path) -> None:
    cache = FileCache(storage_dir=tmp_path)
    token = cache.put(b"content", original_name="experiment.exe")
    cached = cache.get(token)

    assert cached.path.suffix == ".xlsx"
    assert cached.path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("suffix", [".xlsx", ".xls", ".xlsm", ".csv", ".txt"])
def test_cache_preserves_supported_table_suffix(tmp_path: Path, suffix: str) -> None:
    cache = FileCache(storage_dir=tmp_path)
    token = cache.put(b"content", original_name=f"experiment{suffix}")

    assert cache.get(token).path.suffix == suffix


@pytest.mark.parametrize(
    ("keyword", "value"),
    [
        ("ttl_seconds", 0),
        ("ttl_seconds", -1),
        ("ttl_seconds", True),
        ("ttl_seconds", float("nan")),
        ("max_entries", 0),
        ("max_entries", True),
    ],
)
def test_cache_rejects_invalid_limits(tmp_path: Path, keyword: str, value: object) -> None:
    with pytest.raises(ValueError):
        FileCache(storage_dir=tmp_path, **{keyword: value})  # type: ignore[arg-type]
