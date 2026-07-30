# Сборка desktop-приложения

Desktop-версия упаковывает существующий React-интерфейс и FastAPI-backend в
одно устанавливаемое приложение:

- Windows x64 — установщик `GasHydrateAnalyzerSetup.exe`;
- macOS — `GasHydrate Analyzer.app`, архив `.zip` и образ `.dmg`.

Пользователю не требуется отдельно устанавливать Python, Node.js или запускать
локальный сервер.

## Как устроена сборка

1. Vite собирает frontend в `frontend/dist`.
2. PyInstaller создаёт автономный `GasHydrateBackend` со всеми Python- и
   нативными зависимостями.
3. Electron запускает backend только на `127.0.0.1`, выбирает свободный порт и
   открывает React-интерфейс в отдельном окне.
4. Electron Forge помещает frontend, backend и Electron runtime в
   platform-specific пакет.

Локальный API защищён случайным токеном текущего запуска и HttpOnly-cookie.
Backend завершается вместе с основным окном приложения.

## Требования

Общие:

- Python 3.10+;
- `uv`;
- Node.js 22.12+;
- `npm`.

Сборку необходимо выполнять на целевой операционной системе:

- Windows-артефакты собираются на Windows;
- macOS-артефакты собираются на macOS;
- Intel и Apple Silicon являются разными macOS-сборками.

Для подписанной macOS-сборки дополнительно нужны Xcode Command Line Tools и
учётная запись Apple Developer.

## Первая установка

Все команды выполняются из `web_app`:

```bash
uv sync --frozen
npm ci
npm --prefix frontend ci
```

`uv sync` устанавливает зависимости backend и PyInstaller. Корневой `npm ci`
устанавливает Electron Forge, а отдельный `npm ci` внутри `frontend` —
React/Vite-зависимости.

## Создание установщика

```bash
npm run desktop:make
```

Команда последовательно:

1. собирает production frontend;
2. упаковывает Python-backend в режиме `onedir`;
3. создаёт Electron-пакет;
4. создаёт установщик для текущей ОС.

Результаты находятся в:

```text
web_app/out/make/
```

На Windows итоговым пользовательским файлом является:

```text
GasHydrateAnalyzerSetup.exe
```

На macOS создаются `.dmg` и `.zip`; внутри упакованной директории также
находится `GasHydrate Analyzer.app`.

## Создание распакованного приложения

Для диагностики упаковки без создания установщика:

```bash
npm run desktop:package
```

Результат находится в `web_app/out/`. Это всё ещё production-упаковка, но без
финального `.exe`/`.dmg`.

Отдельно подготовить только frontend и backend:

```bash
npm run desktop:prepare
```

Промежуточный backend создаётся в:

```text
web_app/.desktop-build/backend/GasHydrateBackend/
```

## Windows

Откройте PowerShell на Windows x64:

```powershell
cd web_app
uv sync --frozen
npm ci
npm --prefix frontend ci
npm run desktop:make
```

Неподписанный установщик собирается без сертификата, но Windows SmartScreen
может показать предупреждение.

Для подписи укажите PFX-сертификат:

```powershell
$env:WINDOWS_CERTIFICATE_FILE = "C:\certificates\gashydrate.pfx"
$env:WINDOWS_CERTIFICATE_PASSWORD = "password"
npm run desktop:make
```

Пароль не следует сохранять в `.env` или коммитить в Git.

## macOS

Команды выполняются на Mac той архитектуры, для которой выпускается приложение:

```bash
cd web_app
uv sync --frozen
npm ci
npm --prefix frontend ci
npm run desktop:make
```

Без сертификата создаётся локальная неподписанная сборка. Для распространения
приложения вне Mac App Store нужны подпись Developer ID и notarization.

Переменные подписанной сборки:

```bash
export APPLE_SIGNING_IDENTITY="Developer ID Application: Company Name (TEAMID)"
export APPLE_ID="developer@example.com"
export APPLE_ID_PASSWORD="app-specific-password"
export APPLE_TEAM_ID="TEAMID"
npm run desktop:make
```

`APPLE_ID_PASSWORD` — app-specific password, а не основной пароль Apple ID.
Секреты следует хранить в менеджере секретов CI или локальном keychain.

## Логи установленного приложения

Если backend не запускается, Electron показывает путь к файлу `desktop.log`.
Стандартные каталоги:

- Windows: `%APPDATA%\GasHydrate Analyzer\logs`;
- macOS: `~/Library/Logs/GasHydrate Analyzer`.

## Команды

| Команда | Результат |
| --- | --- |
| `npm run desktop:frontend` | Только production-сборка React |
| `npm run desktop:backend` | Только PyInstaller bundle |
| `npm run desktop:prepare` | Frontend и backend |
| `npm run desktop:package` | Распакованное Electron-приложение |
| `npm run desktop:make` | Готовый установщик для текущей ОС |

## Ограничения

- Нельзя получить корректный Windows `.exe`, запустив сборку на macOS, и
  наоборот.
- macOS Intel и Apple Silicon рекомендуется выпускать отдельными артефактами.
- Первый production-релиз необходимо проверить на чистой Windows-машине и на
  Mac без установленного Python/Node.js.
- Для публичного распространения обязательны реальные сертификаты подписи.
