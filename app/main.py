"""Servicio deportivo: Salto de Altura, eventos y variables de ficha (PDF SIDC)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

import app.models  # noqa: F401  (registra los modelos en Base.metadata)
from app.api import router as api_router
from app.db.base import Base
from app.db.session import engine



@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS deportistas"))
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS high_jump"))
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(
    title="Suite Deportiva Cuba — Salto de Altura",
    description="Atletas (deportistas), eventos y estadísticas.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(api_router, prefix="")


@app.get("/health")
def health():
    return {"service": "sport-high-jump", "sport": "high_jump", "status": "ok"}
