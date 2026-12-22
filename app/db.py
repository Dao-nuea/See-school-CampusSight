"""Database engine, initialization and FastAPI session dependency."""
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_settings = get_settings()
_connect_args = {"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {}
engine: Engine = create_engine(_settings.database_url, echo=False, connect_args=_connect_args)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """SQLite does not enforce foreign keys unless explicitly enabled."""
    if _settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _ensure_sqlite_parent() -> None:
    if _settings.database_url.startswith("sqlite"):
        # We only create the conventional ./data directory. Custom absolute
        # sqlite URLs are expected to have their parent directory already.
        Path("data").mkdir(parents=True, exist_ok=True)


def init_db() -> None:
    """Create business tables and the FTS5 search virtual table."""
    _ensure_sqlite_parent()
    # Import models for metadata registration.
    from app import models  # noqa: F401

    SQLModel.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE VIRTUAL TABLE IF NOT EXISTS faq_fts "
            "USING fts5(title, content, tokenize='trigram')"
        )


def get_db():
    with Session(engine) as session:
        yield session
