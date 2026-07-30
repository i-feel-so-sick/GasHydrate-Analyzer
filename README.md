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

Нужны Python 3.10+ и Node.js 18+.

```bash
uv sync --all-groups
cd web_app/frontend
npm ci
```

## Запуск

Desktop:

```bash
uv run thermoviz
```

Web backend из корня репозитория:

```bash
uv run python web_app/backend/run.py
```

Web frontend во втором терминале:

```bash
cd web_app/frontend
npm run dev
```

Штатный backend запускается одним worker: временные токены проанализированных
файлов пока хранятся в памяти процесса. Для горизонтального масштабирования
нужен общий кэш либо гарантированная привязка последовательных запросов к
одному worker.

Параметры окружения приведены в `.env.example` внутри каталогов backend и
frontend. Подробное описание сценария и формул находится в
[`docs/APP_EXPLANATION.md`](docs/APP_EXPLANATION.md), инструкции web-части — в
[`web_app/README.md`](web_app/README.md).

## Проверка

```bash
uv run pytest -q
uv run ruff check .
uv run pyright
cd web_app/frontend
npm run build
```
