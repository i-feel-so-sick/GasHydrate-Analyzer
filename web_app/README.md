# GasHydrate Analyzer — Web App

Самостоятельная web-версия приложения:

- `backend` — FastAPI, парсинг экспериментальных файлов и расчёты;
- `frontend` — React, TypeScript и Plotly;
- `desktop` — упаковка web-приложения в Windows `.exe` и macOS `.app`/`.dmg`;
- `docker-compose.yml` — совместный запуск backend и frontend.

Все команды ниже выполняются из каталога `web_app`. Корневой desktop-проект
для запуска web-приложения не требуется.

## Требования

- Python 3.10+;
- `uv`;
- Node.js 20.19+ в ветке 20.x либо Node.js 22.12+ и `npm`;
- Docker Desktop либо Docker Engine с Compose plugin — только для запуска в
  контейнерах.

## Быстрый старт

Перейдите в каталог приложения:

```bash
cd web_app
```

Подготовьте локальные настройки:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

Windows PowerShell:

```powershell
Copy-Item .\backend\.env.example .\backend\.env
Copy-Item .\frontend\.env.example .\frontend\.env
```

Установите зависимости:

```bash
uv sync --frozen
npm --prefix frontend ci
```

Запустите backend в первом терминале:

```bash
uv run python backend/run.py
```

Запустите frontend во втором терминале, также из `web_app`:

```bash
npm --prefix frontend run dev
```

После запуска:

- frontend: `http://localhost:5173`;
- backend: `http://localhost:8000`;
- проверка backend: `http://localhost:8000/api/health`.

## Локальный запуск через Docker Compose

Текущий Compose-файл предназначен для разработки: backend запускается с
автоперезагрузкой, frontend — через Vite dev server, а исходный код подключается
в контейнеры bind mount-томами. Для публичного production-развёртывания нужны
отдельные production-образы, ASGI-сервер без reload и раздача собранного
frontend через reverse proxy.

Из каталога `web_app` создайте все три файла окружения:

```bash
cp .env.example .env
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

Windows PowerShell:

```powershell
Copy-Item .\.env.example .\.env
Copy-Item .\backend\.env.example .\backend\.env
Copy-Item .\frontend\.env.example .\frontend\.env
```

Соберите и запустите приложение:

```bash
docker compose up --build
```

Остановка:

```bash
docker compose down
```

Удаление контейнеров вместе с томом frontend-зависимостей:

```bash
docker compose down -v
```

Docker собирает backend только из содержимого `web_app`; доступ к корневым
`pyproject.toml` и `src/visualize_app` не используется.

## Desktop-приложение

Web-интерфейс можно собрать в автономное desktop-приложение. Пользователю не
потребуется устанавливать Python, Node.js или вручную запускать backend.
На машине сборки desktop-версии требуется Node.js 22.12+.

Кратко:

```bash
uv sync --frozen
npm ci
npm --prefix frontend ci
npm run desktop:make
```

Windows-версия собирается на Windows, macOS-версия — на macOS. Полная
инструкция, структура пакета, подпись и расположение артефактов описаны в
[`desktop/README.md`](desktop/README.md).

## Архитектура backend

Корнем Python-пакета является `web_app/backend`, основной пакет — `app`.
Внутренние импорты всегда абсолютные, например:

```python
from app.services.parsing.excel_parser import ExcelDataParser
```

Относительные импорты запрещены правилом Ruff `TID252`. Команды backend следует
запускать из `web_app`, как показано выше: локальный launcher и Docker
настраивают путь импорта `backend` без зависимости от корневого desktop-пакета.

## Конфигурация

### `backend/.env`

- `HOST` — интерфейс backend;
- `PORT` — порт backend;
- `RELOAD` — автоматическая перезагрузка при изменении Python-кода;
- `CORS_ORIGINS` — разрешённые frontend-origin через запятую.

Переменные shell имеют приоритет над значениями файла.

### `frontend/.env`

- `VITE_DEV_HOST` — интерфейс Vite;
- `VITE_DEV_PORT` — порт Vite;
- `VITE_BACKEND_URL` — адрес backend для dev-proxy `/api`;
- `VITE_API_BASE` — прямой адрес API. Оставьте пустым при использовании proxy
  или единого origin.

### `.env`

Этот файл используется только Docker Compose:

- `COMPOSE_PROJECT_NAME`;
- `BACKEND_HOST`, `BACKEND_PORT`, `BACKEND_RELOAD`;
- `FRONTEND_HOST`, `FRONTEND_PORT`.

Значения Compose передаются контейнерам напрямую, поэтому вручную
синхронизировать их с вложенными `.env` не требуется.

## Структура

```text
web_app/
├── backend/             FastAPI-приложение и backend-тесты
├── desktop/             Electron launcher, PyInstaller spec и инструкция
├── frontend/            React-приложение и frontend-тесты
├── package.json         команды сборки desktop-приложения
├── pyproject.toml       Python-зависимости web-приложения
├── uv.lock              зафиксированные Python-зависимости
├── docker-compose.yml   совместный запуск
└── .env.example         параметры Docker Compose
```

Backend следует запускать одним worker. Токены загруженных файлов хранятся в
памяти процесса; для нескольких worker потребуется общий кэш или sticky
routing.

## Проверка перед публикацией

Команды выполняются из `web_app`:

```bash
uv run ruff check backend
uv run ruff format --check backend
uv run pyright
uv run pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```
