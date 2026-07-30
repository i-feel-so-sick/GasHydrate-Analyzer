from __future__ import annotations

import os
from pathlib import Path

import uvicorn

BACKEND_DIR = Path(__file__).resolve().parent


def load_env_file(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def main() -> None:
    load_env_file(BACKEND_DIR / ".env")

    # A local scientific UI should not become reachable from the whole LAN
    # merely because the user started it without an .env file.  Deployments
    # that need an external interface can still opt in with HOST=0.0.0.0.
    host = os.getenv("HOST", "127.0.0.1")
    raw_port = os.getenv("PORT", "8000")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"PORT должен быть целым числом, получено {raw_port!r}") from exc
    if not 1 <= port <= 65_535:
        raise ValueError(f"PORT должен быть в диапазоне 1..65535, получено {port}")
    reload = os.getenv("RELOAD", "true").lower() in {"1", "true", "yes", "on"}

    uvicorn.run(
        "app_entry:app",
        host=host,
        port=port,
        reload=reload,
    )


if __name__ == "__main__":
    main()
