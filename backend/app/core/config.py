import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    embedding_dimensions: int
    cors_origins: list[str]
    enable_openai: bool
    openai_model: str
    parse_model: str
    improve_model: str
    openai_parse_model: str
    openai_improve_model: str
    rate_limit_requests_per_hour: int
    max_upload_bytes: int
    max_jd_chars: int
    max_resume_chars: int


def get_settings() -> Settings:
    origins = os.getenv("CORS_ORIGINS", "")
    cors_list = (
        [origin.strip() for origin in origins.split(",") if origin.strip()]
        if origins.strip()
        else (
            ["https://cv-ai-resume-roan.vercel.app"]
            if os.getenv("VERCEL")
            else ["*"]
        )
    )
    default_db = (
        "sqlite:////tmp/phase6_analyses.db"
        if os.getenv("VERCEL")
        else "sqlite:///./phase6_analyses.db"
    )
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        database_url=os.getenv("DATABASE_URL", default_db).strip(),
        embedding_dimensions=int(os.getenv("EMBEDDING_DIMENSIONS", "128")),
        cors_origins=cors_list,
        enable_openai=os.getenv("ENABLE_OPENAI", "true").lower() in {"1", "true", "yes", "on"},
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        parse_model=os.getenv("PARSE_MODEL", "gemini-3.5-flash-lite").strip(),
        improve_model=os.getenv("IMPROVE_MODEL", "gemini-3.8-flash").strip(),
        openai_parse_model=os.getenv("OPENAI_PARSE_MODEL", "gpt-4o-mini").strip(),
        openai_improve_model=os.getenv("OPENAI_IMPROVE_MODEL", os.getenv("OPENAI_MODEL", "gpt-4.1-mini")).strip(),
        rate_limit_requests_per_hour=max(1, int(os.getenv("AI_REQUESTS_PER_HOUR", "25"))),
        max_upload_bytes=5 * 1024 * 1024,
        max_jd_chars=12000,
        max_resume_chars=max(2000, int(os.getenv("MAX_RESUME_CHARS", "20000"))),
    )
