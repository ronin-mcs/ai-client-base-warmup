import os
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./app.db")

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def create_tables() -> None:
    """Create database tables that do not exist yet."""
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if DATABASE_URL.startswith("sqlite"):
        ensure_sqlite_schema()


def ensure_sqlite_schema() -> None:
    """Apply small additive SQLite schema fixes before we add Alembic.

    SQLAlchemy create_all() creates missing tables, but it does not alter
    existing tables. This keeps local MVP databases usable after we add simple
    nullable/defaulted columns.
    """
    with engine.begin() as connection:
        warmup_columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info(warmups)")
        }
        if "processing_status" not in warmup_columns:
            connection.exec_driver_sql(
                "ALTER TABLE warmups ADD COLUMN processing_status VARCHAR(16) NOT NULL DEFAULT 'IDLE'"
            )
        if "processing_token" not in warmup_columns:
            connection.exec_driver_sql(
                "ALTER TABLE warmups ADD COLUMN processing_token VARCHAR(36)"
            )
        if "locked_until" not in warmup_columns:
            connection.exec_driver_sql(
                "ALTER TABLE warmups ADD COLUMN locked_until DATETIME"
            )
        if "business_status" not in warmup_columns:
            connection.exec_driver_sql(
                "ALTER TABLE warmups ADD COLUMN business_status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE'"
            )
            if "is_completed" in warmup_columns:
                connection.exec_driver_sql(
                    "UPDATE warmups SET business_status = 'COMPLETED' WHERE is_completed = 1"
                )

        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_warmups_processing_status ON warmups (processing_status)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_warmups_business_status ON warmups (business_status)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_warmups_processing_token ON warmups (processing_token)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_warmups_locked_until ON warmups (locked_until)"
        )
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_warmups_scheduler_claim "
            "ON warmups (campaign_id, business_status, processing_status, next_touch_at, locked_until)"
        )

        messenger_channel_columns = {
            row[1]
            for row in connection.exec_driver_sql("PRAGMA table_info(messenger_channels)")
        }
        if messenger_channel_columns:
            if "external_phone" not in messenger_channel_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE messenger_channels ADD COLUMN external_phone VARCHAR(64)"
                )
            if "display_name" not in messenger_channel_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE messenger_channels ADD COLUMN display_name VARCHAR(255)"
                )
            if "last_active_at" not in messenger_channel_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE messenger_channels ADD COLUMN last_active_at DATETIME"
                )

            connection.exec_driver_sql(
                "CREATE INDEX IF NOT EXISTS ix_messenger_channels_external_phone "
                "ON messenger_channels (external_phone)"
            )


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
