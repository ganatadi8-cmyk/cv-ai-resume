from contextlib import asynccontextmanager
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Response as WerkzeugResponse

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from analyzer_flask import analyzer_app  # noqa: E402
from app.api.routes import router  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.database.init_db import init_database  # noqa: E402


settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_database()
    yield


app = FastAPI(title="CV AI Resume Studio", lifespan=lifespan)

cors_kwargs = {
    "allow_origins": settings.cors_origins,
    "allow_methods": ["GET", "POST", "DELETE", "OPTIONS"],
    "allow_headers": ["Content-Type", "X-Client-Id"],
    "expose_headers": ["Content-Disposition", "X-Pdf-Unicode-Fallback"],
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


async def _dispatch_to_flask(request: Request) -> Response:
    """Forward incoming FastAPI request into the Flask Resume Analyzer WSGI app."""
    body = await request.body()
    headers = [(k, v) for k, v in request.headers.items() if k.lower() != "host"]
    client_host = request.client.host if request.client else "127.0.0.1"
    builder = EnvironBuilder(
        path=request.url.path,
        query_string=request.url.query,
        method=request.method,
        headers=headers,
        data=body,
        environ_base={"REMOTE_ADDR": client_host},
    )
    environ = builder.get_environ()
    wsgi_resp = WerkzeugResponse.from_app(analyzer_app.wsgi_app, environ)
    resp_headers = {
        k: v
        for k, v in wsgi_resp.headers.items()
        if not k.lower().startswith("access-control-")
    }
    return Response(
        content=wsgi_resp.get_data(),
        status_code=wsgi_resp.status_code,
        headers=resp_headers,
        media_type=wsgi_resp.mimetype,
    )


@app.api_route("/api/analyze", methods=["POST"])
@app.api_route("/api/analyzer/health", methods=["GET"])
async def flask_analyzer_bridge(request: Request) -> Response:
    return await _dispatch_to_flask(request)


@app.get("/")
@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"message": "CV AI Resume Studio API is running", "status": "ok"}


app.include_router(router)

