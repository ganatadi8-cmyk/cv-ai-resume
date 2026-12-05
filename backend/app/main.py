from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import get_settings
from app.database.init_db import init_database


settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(title="GD AI Resume Studio", lifespan=lifespan)

cors_kwargs = {
    "allow_origins": settings.cors_origins,
    "allow_methods": ["GET", "POST", "DELETE", "OPTIONS"],
    "allow_headers": ["Content-Type", "X-Client-Id"],
}
if os.getenv("VERCEL") and not os.getenv("CORS_ORIGINS"):
    cors_kwargs["allow_origin_regex"] = r"^https://cv-ai-resume.*\.vercel\.app$"

app.add_middleware(CORSMiddleware, **cors_kwargs)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.get("/")
@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"message": "GD AI Resume Studio API is running", "status": "ok"}


app.include_router(router)

