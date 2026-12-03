from collections.abc import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def _build_engine(db_url: str):
    is_sqlite = db_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    eng = create_engine(
        db_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


engine = _build_engine(settings.resolved_database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def ensure_schema_columns(target_engine) -> None:
    """Safely add newly introduced columns to pre-existing SQLite/Postgres tables."""
    inspector = inspect(target_engine)
    dialect = target_engine.dialect.name

    migrations: dict[str, list[tuple[str, str]]] = {
        "onboarding_cases": [
            ("submission_channel", "VARCHAR(32) NOT NULL DEFAULT 'ops_console'"),
            ("review_source", "VARCHAR(32) NOT NULL DEFAULT 'auto'"),
            ("reviewed_by_email", "VARCHAR(255)"),
            ("reviewed_at", "TIMESTAMP" if dialect == "postgresql" else "DATETIME"),
            ("last_reminder_sent_at", "TIMESTAMP" if dialect == "postgresql" else "DATETIME"),
        ],
        "uploaded_documents": [
            ("storage_provider", "VARCHAR(32) NOT NULL DEFAULT 'local'"),
            ("storage_key", "VARCHAR(512)"),
            ("file_bytes", "BYTEA" if dialect == "postgresql" else "BLOB"),
        ],
    }

    for table_name, col_defs in migrations.items():
        if not inspector.has_table(table_name):
            continue
        existing = {c["name"] for c in inspector.get_columns(table_name)}
        for col_name, col_sql in col_defs:
            if col_name not in existing:
                with target_engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_sql}"))


def init_db(target_engine=None) -> None:
    """Create database tables if they do not exist and apply backward-compatible column updates."""
    from app import models  # noqa: F401

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    ensure_schema_columns(eng)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
