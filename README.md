# GasHydrate-Analyzer

Приложение для проверки и визуализации экспериментальных данных газогидратных
установок. Репозиторий содержит desktop-интерфейс на CustomTkinter и web-версию
на FastAPI + React. Основной расчёт детерминированный; PyTorch в текущем
расчётном контуре не используется.

Поддерживаются таблицы `.xlsx`, `.xls`, `.xlsm`, `.csv` и `.txt`. Приложение
проверяет временную шкалу и числовые каналы, строит отдельные и совмещённые
графики, позволяет выбрать начало и конец процесса и рассчитывает показатели
перехода газа и раствора в гидрат.

## Установка

Для desktop нужны Python 3.10+ и `uv`. Web-приложению дополнительно требуется
Node.js 20.19+ в ветке 20.x либо Node.js 22.12+.

```bash
uv sync --all-groups
```

## Запуск

Desktop:

```bash
uv run thermoviz
```

Web-приложение устанавливается и запускается из собственного каталога:

```bash
cd web_app
uv sync --frozen
npm --prefix frontend ci
```

Подробный быстрый старт backend, frontend и Docker приведён в
[`web_app/README.md`](web_app/README.md).

Web-интерфейс также собирается в автономное desktop-приложение:

- Windows — установщик `.exe`;
- macOS — `.app`, `.dmg` и `.zip`.

Инструкция по локальной и подписанной сборке:
[`web_app/desktop/README.md`](web_app/desktop/README.md).

Штатный backend запускается одним worker: временные токены проанализированных
файлов пока хранятся в памяти процесса. Для горизонтального масштабирования
нужен общий кэш либо гарантированная привязка последовательных запросов к
одному worker.

Параметры окружения приведены в `.env.example` внутри каталогов backend и
frontend. Подробное описание сценария и формул находится в
[`docs/APP_EXPLANATION.md`](docs/APP_EXPLANATION.md), инструкции web-части — в
[`web_app/README.md`](web_app/README.md).

## Проверка

Desktop:

```bash
uv run pytest -q
uv run ruff check .
uv run pyright
```

Команды проверки web-приложения приведены в
[`web_app/README.md`](web_app/README.md#проверка-перед-публикацией).
