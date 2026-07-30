"""HTTP-слой: FastAPI-роутеры по доменам (reference, analyze, transition)."""

from app.api.reference import router as reference_router

__all__ = ["reference_router"]
