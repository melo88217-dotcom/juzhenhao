from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
if settings.database_url.startswith("sqlite"):
    db_path = settings.database_url.rsplit("///", 1)[-1]
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False, "timeout": 5} if settings.database_url.startswith("sqlite") else {},
    pool_pre_ping=True,
)

if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def ensure_schema_compatibility(target_engine: Engine = engine) -> None:
    inspector = inspect(target_engine)
    if "platform_accounts" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("platform_accounts")}
    if "executor_id" not in columns:
        with target_engine.begin() as connection:
            connection.execute(text("ALTER TABLE platform_accounts ADD COLUMN executor_id VARCHAR(36)"))
    inspector = inspect(target_engine)
    if "executor_commands" in inspector.get_table_names():
        command_columns = {column["name"] for column in inspector.get_columns("executor_commands")}
        if "requires_human_reason" not in command_columns:
            with target_engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE executor_commands ADD COLUMN requires_human_reason VARCHAR(300)")
                )
    inspector = inspect(target_engine)
    if "executor_nodes" in inspector.get_table_names():
        node_columns = {column["name"] for column in inspector.get_columns("executor_nodes")}
        if "enabled" not in node_columns:
            with target_engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE executor_nodes ADD COLUMN enabled BOOLEAN NOT NULL DEFAULT TRUE")
                )
    inspector = inspect(target_engine)
    if "videos" in inspector.get_table_names():
        video_columns = {column["name"] for column in inspector.get_columns("videos")}
        additions = {
            "shares": "INTEGER",
            "is_published": "BOOLEAN NOT NULL DEFAULT TRUE",
            "last_synced_at": "DATETIME",
        }
        with target_engine.begin() as connection:
            for name, column_type in additions.items():
                if name not in video_columns:
                    connection.execute(text(f"ALTER TABLE videos ADD COLUMN {name} {column_type}"))
    inspector = inspect(target_engine)
    if "video_metric_snapshots" in inspector.get_table_names():
        snapshot_columns = {column["name"] for column in inspector.get_columns("video_metric_snapshots")}
        if "shares" not in snapshot_columns:
            with target_engine.begin() as connection:
                connection.execute(text("ALTER TABLE video_metric_snapshots ADD COLUMN shares INTEGER"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
