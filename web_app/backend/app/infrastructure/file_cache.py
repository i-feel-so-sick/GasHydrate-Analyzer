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

import secrets
import tempfile
import threading
import time
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import Final

#: TTL записи кэша по умолчанию, сек (30 минут).
DEFAULT_TTL_SECONDS: Final[float] = 30 * 60.0

#: Максимальное число одновременно хранимых файлов.
DEFAULT_MAX_ENTRIES: Final[int] = 64


@dataclass
class _CachedFile:
    """Служебная запись кэша."""

    path: Path
    original_name: str
    installation_key: str | None
    created_at: float
    expires_at: float
    metadata: dict[str, str] = field(default_factory=dict)


class FileCacheError(Exception):
    """Ошибки уровня файлового кэша (токен не найден / истёк)."""


class FileCache:
    """Потокобезопасный кэш временных файлов с TTL.

    Attributes:
        ttl_seconds: Время жизни каждой записи в секундах.
        max_entries: Лимит одновременно хранимых записей; при переполнении
            выселяется самая старая.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        max_entries: int = DEFAULT_MAX_ENTRIES,
        storage_dir: Path | None = None,
    ) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._storage_dir = storage_dir or Path(tempfile.gettempdir()) / "gashydrate_cache"
        self._storage_dir.mkdir(parents=True, exist_ok=True)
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
        token = secrets.token_urlsafe(16)
        suffix = Path(original_name).suffix or ".xlsx"
        file_path = self._storage_dir / f"{token}{suffix}"
        file_path.write_bytes(content)

        now = time.monotonic()
        entry = _CachedFile(
            path=file_path,
            original_name=original_name,
            installation_key=installation_key,
            created_at=now,
            expires_at=now + self._ttl,
            metadata=dict(metadata or {}),
        )
        with self._lock:
            self._entries[token] = entry
            self._evict_if_needed_locked()
        return token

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
            entry = self._entries.get(token)
            if entry is None:
                raise FileCacheError(f"Токен '{token}' не найден или истёк")
            now = time.monotonic()
            if entry.expires_at < now:
                self._forget_locked(token)
                raise FileCacheError(f"Файл по токену '{token}' устарел, загрузите заново")
            # Продлеваем TTL при каждом обращении — скользящее окно.
            entry.expires_at = now + self._ttl
            return entry

    def forget(self, token: str) -> None:
        """Удалить запись и связанный файл на диске.

        Args:
            token: Ранее выданный токен. Если токена нет — no-op.
        """
        with self._lock:
            self._forget_locked(token)

    def purge_expired(self) -> int:
        """Пройтись по записям и удалить все истёкшие.

        Returns:
            Число удалённых записей.
        """
        now = time.monotonic()
        with self._lock:
            expired = [token for token, entry in self._entries.items() if entry.expires_at < now]
            for token in expired:
                self._forget_locked(token)
        return len(expired)

    # ------------------------------------------------------------------
    # Приватные утилиты (требуют уже захваченного self._lock)
    # ------------------------------------------------------------------

    def _evict_if_needed_locked(self) -> None:
        """Удалить самую старую запись, если превышен лимит."""
        if len(self._entries) <= self._max_entries:
            return
        oldest_token = min(
            self._entries.keys(),
            key=lambda token: self._entries[token].created_at,
        )
        self._forget_locked(oldest_token)

    def _forget_locked(self, token: str) -> None:
        """Удалить запись и файл на диске; работает только под ``self._lock``."""
        entry = self._entries.pop(token, None)
        if entry is None:
            return
        try:
            entry.path.unlink(missing_ok=True)
        except OSError:
            # Ошибки удаления временных файлов не критичны — логируется выше
            pass


#: Глобальный кэш по умолчанию (один процесс — один экземпляр).
_DEFAULT_CACHE: FileCache | None = None


def get_file_cache() -> FileCache:
    """Вернуть процесс-глобальный кэш.

    Returns:
        Синглтон-кэш, создаваемый лениво при первом обращении.
    """
    global _DEFAULT_CACHE
    if _DEFAULT_CACHE is None:
        _DEFAULT_CACHE = FileCache()
    return _DEFAULT_CACHE


__all__ = [
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_TTL_SECONDS",
    "FileCache",
    "FileCacheError",
    "get_file_cache",
]
