from sqlalchemy import inspect, text

from app.database.session import Base, engine
from app.models.ai_cache import AICache  # noqa: F401
from app.models.analysis import Analysis  # noqa: F401
from app.models.rate_limit import RateLimit  # noqa: F401


def init_database() -> None:
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    if inspector.has_table("analyses"):
        columns = {col["name"] for col in inspector.get_columns("analyses")}
        if "client_id" not in columns:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE analyses ADD COLUMN client_id VARCHAR(64)"))

