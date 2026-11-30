from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import AsyncSessionLocal, init_db
from app.routers import analysis, mlops, webhooks
from app.services.seed_service import seed_demo_data


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_demo_data(session)
    yield


app = FastAPI(
    title="TraceLoop Change Graph & Correlation API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(webhooks.router)
app.include_router(analysis.router)
app.include_router(mlops.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "traceloop-api"}
