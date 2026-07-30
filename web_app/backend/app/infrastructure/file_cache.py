"""
Кэш загруженных пользователем файлов по коротким токенам.

Модуль решает одну проблему: между запросом ``POST /api/analyze`` и
последующим ``POST /api/transition`` клиент не должен перезагружать файл.
Сервер временно хранит его содержимое во временной директории и выдаёт
``file_token`` — короткий идентификатор, по которому файл можно получить снова.

Текущая реализация — потокобезопасный ``ThreadingLock``-based in-memory кэш
с TTL и принудительным выселением самых старых записей при переполнении.
Для горизонтального масштабирования на несколько воркеров его нужно будет
заменить на Redis/файловый shared-storage, но единственный шов — класс
``FileCache``, интерфейс останется тем же.
"""

from __future__ import annotations

import math
import os
import secrets
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Final
from typing import Iterator

if TYPE_CHECKING:
    from app.services.transition_snapshot import TransitionSnapshot

#: TTL записи кэша по умолчанию, сек (30 минут).
DEFAULT_TTL_SECONDS: Final[float] = 30 * 60.0

#: Максимальное число одновременно хранимых файлов.
DEFAULT_MAX_ENTRIES: Final[int] = 64

#: Общий бюджет файлов и компактных transition-снимков (256 МиБ).
DEFAULT_MAX_BYTES: Final[int] = 256 * 1024 * 1024

# Only these suffixes are ever written to the cache directory.  Apart from
# preventing surprising filenames, this keeps the parser selection explicit.
_ALLOWED_SUFFIXES: Final[frozenset[str]] = frozenset({".xlsx", ".xls", ".xlsm", ".csv", ".txt"})


@dataclass
class _CachedFile:
    """Служебная запись кэша."""

    path: Path
    original_name: str
    installation_key: str | None
    created_at: float
    expires_at: float
    content_bytes: int
    metadata: dict[str, str] = field(default_factory=dict)
    transition_snapshot: TransitionSnapshot | None = None
    active_readers: int = 0
    pending_delete: bool = False

    @property
    def stored_bytes(self) -> int:
        """Return file bytes plus the attached compact in-memory snapshot."""
        snapshot_bytes = (
            self.transition_snapshot.byte_size if self.transition_snapshot is not None else 0
        )
        return self.content_bytes + snapshot_bytes


class FileCacheError(Exception):
    """Ошибки уровня файлового кэша (токен не найден / истёк)."""


class FileCache:
    """Потокобезопасный кэш временных файлов с TTL.

    Attributes:
        ttl_seconds: Время жизни каждой записи в секундах.
        max_entries: Лимит одновременно хранимых записей; при переполнении
            выселяется самая старая.
        max_bytes: Общий бюджет байтов файлов и transition-снимков. Если все
            подходящие для выселения записи заняты, новая запись отклоняется.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        max_bytes: int = DEFAULT_MAX_BYTES,
        storage_dir: Path | None = None,
    ) -> None:
        if (
            not isinstance(ttl_seconds, (int, float))
            or isinstance(ttl_seconds, bool)
            or not math.isfinite(ttl_seconds)
            or ttl_seconds <= 0
        ):
            raise ValueError("ttl_seconds должен быть положительным числом")
        if not isinstance(max_entries, int) or isinstance(max_entries, bool) or max_entries <= 0:
            raise ValueError("max_entries должен быть положительным целым числом")
        if not isinstance(max_bytes, int) or isinstance(max_bytes, bool) or max_bytes <= 0:
            raise ValueError("max_bytes должен быть положительным целым числом")
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._temporary_directory: tempfile.TemporaryDirectory[str] | None = None
        if storage_dir is None:
            # A unique directory avoids cross-worker eviction and is cleaned on
            # normal process shutdown together with any orphaned cache files.
            self._temporary_directory = tempfile.TemporaryDirectory(prefix="gashydrate_cache_")
            self._storage_dir = Path(self._temporary_directory.name)
        else:
            self._storage_dir = storage_dir
        self._storage_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._entries: dict[str, _CachedFile] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Публичный API
    # ------------------------------------------------------------------

    def put(
        self,
        content: bytes,
        *,
        original_name: str,
        installation_key: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> str:
        """Сохранить содержимое файла и вернуть токен.

        Args:
            content: Сырые байты загруженного файла.
            original_name: Имя файла от клиента (для UX и логов).
            installation_key: Ключ установки, с которой связан файл, если
                уже известен.
            metadata: Произвольные строковые метаданные.

        Returns:
            Короткий URL-safe токен для последующего извлечения.
        """
        token, entry, now = self._create_entry(
            content,
            original_name=original_name,
            installation_key=installation_key,
            metadata=metadata,
        )
        with self._lock:
            self._purge_expired_locked(now)
            try:
                self._ensure_capacity_locked(
                    additional_entries=1,
                    additional_bytes=entry.stored_bytes,
                )
            except FileCacheError:
                self._unlink_entry(entry)
                raise
            self._entries[token] = entry
        return token

    @contextmanager
    def put_and_checkout(
        self,
        content: bytes,
        *,
        original_name: str,
        installation_key: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> Iterator[tuple[str, _CachedFile]]:
        """Atomically store and pin a new file while its first analysis runs.

        The returned token cannot be evicted between ``put`` and ``checkout``
        and remains registered for the follow-up transition request.
        """
        token, entry, now = self._create_entry(
            content,
            original_name=original_name,
            installation_key=installation_key,
            metadata=metadata,
        )
        with self._lock:
            self._purge_expired_locked(now)
            try:
                self._ensure_capacity_locked(
                    additional_entries=1,
                    additional_bytes=entry.stored_bytes,
                )
            except FileCacheError:
                self._unlink_entry(entry)
                raise
            entry.active_readers = 1
            self._entries[token] = entry
        try:
            yield token, entry
        except BaseException:
            self.forget(token)
            raise
        finally:
            with self._lock:
                entry.active_readers -= 1
                if entry.pending_delete and entry.active_readers == 0:
                    self._unlink_entry(entry)
                    self._evict_if_needed_locked()
                elif entry.active_readers == 0:
                    # A slow initial analysis must still return a token with a
                    # full TTL window, measured from completion rather than upload.
                    entry.expires_at = time.monotonic() + self._ttl
                    self._evict_if_needed_locked(protected_token=token)

    def get(self, token: str) -> _CachedFile:
        """Получить запись по токену, обновив счётчик.

        Args:
            token: Ранее выданный токен.

        Returns:
            Полная запись ``_CachedFile`` (путь, имя, метаданные).

        Raises:
            FileCacheError: Токен не найден или истёк.
        """
        with self._lock:
            return self._get_locked(token)

    @contextmanager
    def checkout(self, token: str) -> Iterator[_CachedFile]:
        """Временно закрепить файл в кэше на время чтения.

        Запись сразу перестаёт выдаваться новым запросам после истечения TTL
        или выселения, но физический файл удаляется только после завершения
        уже начатого расчёта. Это закрывает гонку ``get()`` → eviction → parse.
        """
        with self._lock:
            entry = self._get_locked(token)
            entry.active_readers += 1
        try:
            yield entry
        finally:
            with self._lock:
                entry.active_readers -= 1
                if entry.pending_delete and entry.active_readers == 0:
                    self._unlink_entry(entry)
                    self._evict_if_needed_locked()
                elif entry.active_readers == 0:
                    entry.expires_at = time.monotonic() + self._ttl
                    self._evict_if_needed_locked(protected_token=token)

    def forget(self, token: str) -> None:
        """Удалить запись и связанный файл на диске.

        Args:
            token: Ранее выданный токен. Если токена нет — no-op.
        """
        with self._lock:
            self._forget_locked(token)

    def set_transition_snapshot(
        self,
        token: str,
        snapshot: TransitionSnapshot,
    ) -> None:
        """Atomically attach the immutable transition projection to a token.

        The full parsed dataset is intentionally not retained.  Analyze calls
        this while the entry is pinned by :meth:`put_and_checkout`, so a
        successful response always exposes either a complete snapshot or no
        token at all.

        Raises:
            FileCacheError: The token was removed before the snapshot could be
                attached.
        """
        with self._lock:
            entry = self._entries.get(token)
            if entry is None or entry.pending_delete:
                raise FileCacheError(f"Токен '{token}' не найден или истёк")
            previous_snapshot = entry.transition_snapshot
            previous_bytes = previous_snapshot.byte_size if previous_snapshot is not None else 0
            if entry.content_bytes + snapshot.byte_size > self._max_bytes:
                raise FileCacheError("Файл и данные перехода превышают общий лимит файлового кэша")
            self._ensure_capacity_locked(
                additional_bytes=snapshot.byte_size - previous_bytes,
                protected_token=token,
            )
            entry.transition_snapshot = snapshot

    def purge_expired(self) -> int:
        """Пройтись по записям и удалить все истёкшие.

        Returns:
            Число удалённых записей.
        """
        now = time.monotonic()
        with self._lock:
            return self._purge_expired_locked(now)

    # ------------------------------------------------------------------
    # Приватные утилиты (требуют уже захваченного self._lock)
    # ------------------------------------------------------------------

    def _ensure_capacity_locked(
        self,
        *,
        additional_entries: int = 0,
        additional_bytes: int = 0,
        protected_token: str | None = None,
    ) -> None:
        """Free enough idle entries before admitting new cache data.

        Unlike post-insertion eviction, this check cannot leave the logical
        cache above its configured limits when every existing entry is pinned
        by an in-flight request.
        """
        while (
            len(self._entries) + additional_entries > self._max_entries
            or self._stored_bytes_locked() + additional_bytes > self._max_bytes
        ):
            candidates = [
                token
                for token, entry in self._entries.items()
                if token != protected_token and entry.active_readers == 0
            ]
            if not candidates:
                raise FileCacheError(
                    "Кэш временно заполнен активными анализами; повторите запрос позже"
                )
            oldest_token = min(
                candidates,
                key=lambda token: self._entries[token].created_at,
            )
            self._forget_locked(oldest_token)

    def _evict_if_needed_locked(self, *, protected_token: str | None = None) -> None:
        """Удалить старые неиспользуемые записи до лимита.

        Активные readers и только что добавленный token не выселяются. Новые
        данные проходят admission-check до вставки, поэтому отсутствие
        кандидатов здесь означает только уже закреплённое состояние.
        """
        while (
            len(self._entries) > self._max_entries or self._stored_bytes_locked() > self._max_bytes
        ):
            candidates = [
                token
                for token, entry in self._entries.items()
                if token != protected_token and entry.active_readers == 0
            ]
            if not candidates:
                return
            oldest_token = min(
                candidates,
                key=lambda token: self._entries[token].created_at,
            )
            self._forget_locked(oldest_token)

    def _stored_bytes_locked(self) -> int:
        """Return the approximate cache footprint; caller must hold the lock."""
        return sum(entry.stored_bytes for entry in self._entries.values())

    def _create_entry(
        self,
        content: bytes,
        *,
        original_name: str,
        installation_key: str | None,
        metadata: dict[str, str] | None,
    ) -> tuple[str, _CachedFile, float]:
        """Write a private cache file and build its in-memory entry."""
        content_bytes = len(content)
        if content_bytes > self._max_bytes:
            raise FileCacheError("Файл превышает общий лимит файлового кэша")
        token = secrets.token_urlsafe(16)
        suffix = Path(original_name).suffix.lower()
        if suffix not in _ALLOWED_SUFFIXES:
            suffix = ".xlsx"
        file_path = self._storage_dir / f"{token}{suffix}"
        descriptor = os.open(file_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as cache_file:
                cache_file.write(content)
        except BaseException:
            file_path.unlink(missing_ok=True)
            raise

        now = time.monotonic()
        entry = _CachedFile(
            path=file_path,
            original_name=original_name,
            installation_key=installation_key,
            created_at=now,
            expires_at=now + self._ttl,
            content_bytes=content_bytes,
            metadata=dict(metadata or {}),
        )
        return token, entry, now

    def _get_locked(self, token: str) -> _CachedFile:
        """Получить живую запись; вызывается только под ``self._lock``."""
        entry = self._entries.get(token)
        if entry is None:
            raise FileCacheError(f"Токен '{token}' не найден или истёк")
        now = time.monotonic()
        if entry.expires_at <= now:
            if entry.active_readers == 0:
                self._forget_locked(token)
                raise FileCacheError(f"Файл по токену '{token}' устарел, загрузите заново")
            # An in-flight reader pins the logical token as well as the file.
            # This also permits a concurrent follow-up request to reuse it.
            entry.expires_at = now + self._ttl
        # Продлеваем TTL при каждом обращении — скользящее окно.
        entry.expires_at = now + self._ttl
        return entry

    def _purge_expired_locked(self, now: float) -> int:
        """Удалить истёкшие записи; вызывается только под ``self._lock``."""
        expired = [
            token
            for token, entry in self._entries.items()
            if entry.active_readers == 0 and entry.expires_at <= now
        ]
        for token in expired:
            self._forget_locked(token)
        return len(expired)

    def _forget_locked(self, token: str) -> None:
        """Удалить запись и файл на диске; работает только под ``self._lock``."""
        entry = self._entries.pop(token, None)
        if entry is None:
            return
        entry.pending_delete = True
        if entry.active_readers:
            return
        self._unlink_entry(entry)

    @staticmethod
    def _unlink_entry(entry: _CachedFile) -> None:
        """Удалить физический файл записи, не выбрасывая ошибку очистки."""
        try:
            entry.path.unlink(missing_ok=True)
        except OSError:
            # Ошибки удаления временных файлов не критичны — логируется выше
            pass


#: Глобальный кэш по умолчанию (один процесс — один экземпляр).
_DEFAULT_CACHE: FileCache | None = None
_DEFAULT_CACHE_LOCK = threading.Lock()


def get_file_cache() -> FileCache:
    """Вернуть процесс-глобальный кэш.

    Returns:
        Синглтон-кэш, создаваемый лениво при первом обращении.
    """
    global _DEFAULT_CACHE
    if _DEFAULT_CACHE is None:
        with _DEFAULT_CACHE_LOCK:
            if _DEFAULT_CACHE is None:
                _DEFAULT_CACHE = FileCache()
    return _DEFAULT_CACHE


__all__ = [
    "DEFAULT_MAX_BYTES",
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "FileCache",
    "FileCacheError",
    "get_file_cache",
]
