from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import router as metrics_router

app = FastAPI(title="Kanban Metrics")
app.include_router(metrics_router)
