"""
Настройка pytest для тестов web-бэкенда.

Добавляет ``web_app/backend`` в ``sys.path``, чтобы тесты могли импортировать
``app.*`` без переноса пакета наружу.

Плюс — общие фикстуры: ``autoclave_xlsx`` создаёт временный Excel-файл с
минимально валидным датасетом для Автоклава (колонки §5.1), которого хватает
и парсеру, и интеграционным тестам ``/api/installations/analyze`` + ``/api/transition``.
"""

from __future__ import annotations

import sys
from datetime import datetime
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))


@pytest.fixture
def autoclave_xlsx(tmp_path: Path) -> Path:
    """Сгенерировать временный Excel-файл под профиль установки «Автоклав».

    Датасет: 60 строк с шагом 1 минута. Давление падает линейно с 300 до
    250 единиц датчика (0.1 бар), то есть с 30 до 25 бар; температура газа
    падает с 20 до 5 °C; температура жидкости — с 19 до 4 °C. Этого достаточно,
    чтобы:

    * парсер прочитал три обязательные колонки §5.1;
    * ``compute_transition`` получил $\\Delta P < 0$ и $\\Delta T > 0$.

    Returns:
        Путь к сгенерированному ``.xlsx`` в каталоге ``tmp_path``.
    """
    rows = 60
    start = datetime(2024, 1, 1, 12, 0, 0)
    dataframe = pd.DataFrame(
        {
            "Время": [start + timedelta(minutes=i) for i in range(rows)],
            "Давление": [300.0 - (50.0 * i / (rows - 1)) for i in range(rows)],
            "ТемператураГаза": [20.0 - (15.0 * i / (rows - 1)) for i in range(rows)],
            "ТемператураЖидкости": [19.0 - (15.0 * i / (rows - 1)) for i in range(rows)],
        }
    )
    file_path = tmp_path / "autoclave.xlsx"
    dataframe.to_excel(file_path, index=False)
    return file_path
