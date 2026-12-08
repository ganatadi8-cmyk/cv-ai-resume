import os

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ENABLE_OPENAI"] = "true"
os.environ["AI_REQUESTS_PER_HOUR"] = "100"
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("Gemini_API_Key", None)
os.environ.pop("Gemini_API_Key_3", None)
os.environ.pop("RESUME_ANALYZER", None)

import pytest
from fastapi.testclient import TestClient

from analyzer_flask import reset_analyzer_state
from app.database.session import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def reset_database():
    reset_analyzer_state()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    reset_analyzer_state()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
