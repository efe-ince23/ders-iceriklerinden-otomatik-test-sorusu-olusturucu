"""FastAPI application entry point for Dersmatik."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import auth, files, health, history, questions, topics, search, generated_questions

DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def _get_cors_origins() -> list[str]:
    """Return allowed CORS origins from environment or local defaults."""
    raw_origins = os.getenv("CORS_ORIGINS", "")
    extra = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    return list(dict.fromkeys([*DEFAULT_CORS_ORIGINS, *extra]))


app = FastAPI(
    title="Dersmatik API",
    description="Ders içeriklerinden otomatik soru oluşturma sistemi backend servisi.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(files.router)
app.include_router(questions.router)
app.include_router(topics.router)
app.include_router(search.router)
app.include_router(generated_questions.router)
app.include_router(auth.router)
app.include_router(history.router)
