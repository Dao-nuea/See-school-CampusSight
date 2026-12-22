import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
TEST_DB = TESTS / "test_app.db"
TEST_UPLOADS = TESTS / "test_uploads"

# Must be set before importing app.config / app.db.
os.environ["DATABASE_URL"] = "sqlite:///./tests/test_app.db"
os.environ["UPLOAD_DIR"] = "./tests/test_uploads"
os.environ["LLM_API_KEY"] = "test-key-not-real"
os.environ["LLM_MODEL"] = "glm-4.6v-flash"
os.environ["WEATHER_CITY"] = "武汉"
os.environ["LLM_TIMEOUT_SECONDS"] = "5"
os.environ["WEATHER_TIMEOUT_SECONDS"] = "5"

if TEST_DB.exists():
    TEST_DB.unlink()
if TEST_UPLOADS.exists():
    shutil.rmtree(TEST_UPLOADS, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_tables():
    from datetime import datetime

    from sqlalchemy import delete, text
    from sqlmodel import Session

    from app.db import engine, init_db
    from app.models import ChatSession, CampusPlace, FaqChunk, ImageAsset, Message, RouteHint

    init_db()
    with Session(engine) as db:
        for model in (Message, ImageAsset, ChatSession, RouteHint, CampusPlace, FaqChunk):
            db.execute(delete(model))
        db.execute(text("DELETE FROM faq_fts"))
        db.commit()

    if TEST_UPLOADS.exists():
        for path in TEST_UPLOADS.iterdir():
            if path.is_file():
                path.unlink()
    yield
