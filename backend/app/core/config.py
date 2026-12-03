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


@lru_cache
def get_settings() -> Settings:
    origins = os.getenv("CORS_ORIGINS", "*")
    default_db = (
        "sqlite:////tmp/phase6_analyses.db"
        if os.getenv("VERCEL")
        else "sqlite:///./phase6_analyses.db"
    )
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        database_url=os.getenv("DATABASE_URL", default_db).strip(),
        embedding_dimensions=int(os.getenv("EMBEDDING_DIMENSIONS", "128")),
        cors_origins=[origin.strip() for origin in origins.split(",")],
        enable_openai=os.getenv("ENABLE_OPENAI", "true").lower() in {"1", "true", "yes", "on"},
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
    )
