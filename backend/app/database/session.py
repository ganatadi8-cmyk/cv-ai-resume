from collections.abc import Generator
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
engine_kwargs = {"pool_pre_ping": True}
if settings.database_url.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}
    if ":memory:" in settings.database_url:
        engine_kwargs["poolclass"] = StaticPool

engine = create_engine(settings.database_url, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
_db_init_lock = Lock()
_db_initialized = False


def get_db() -> Generator[Session, None, None]:
    global _db_initialized
    if settings.app_env != "test" and not _db_initialized:
        with _db_init_lock:
            if not _db_initialized:
                from app.database.init_db import init_database

                init_database()
                _db_initialized = True
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

