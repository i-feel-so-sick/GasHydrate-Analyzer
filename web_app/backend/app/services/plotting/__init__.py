"""
Построение графиков Plotly под установки.

Для каждой установки из :data:`CHART_BUILDER_REGISTRY` можно получить
``ChartBuilder``. Все билдеры сейчас — экземпляры единого
``RoleBasedChartBuilder``, различающиеся только набором ролей и визуальной
конфигурацией. При необходимости сложных комбинированных графиков для
конкретной установки достаточно подкласса/отдельного билдера с регистрацией.
"""

from .builder import CHART_BUILDER_REGISTRY
from .builder import ChartBuilder
from .builder import RoleBasedChartBuilder
from .builder import resolve_chart_builder

__all__ = [
    "CHART_BUILDER_REGISTRY",
    "ChartBuilder",
    "RoleBasedChartBuilder",
    "resolve_chart_builder",
]
