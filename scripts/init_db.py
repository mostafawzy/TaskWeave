"""Initialize the local SQLite database for Phase 1."""

from __future__ import annotations

from app.config.settings import get_settings
from app.core.logging import configure_logging, get_logger
from app.storage.sqlite import SQLiteStorage


def main() -> None:
    settings = get_settings()
    configure_logging(settings.app.log_level)
    logger = get_logger("scripts.init_db")

    storage = SQLiteStorage(settings.app.database_url)
    storage.initialize()
    logger.info(
        "Database initialized successfully at %s",
        settings.app.database_url,
        extra={"event": "db_initialized"},
    )
    print(f"Database initialized: {settings.app.database_url}")


if __name__ == "__main__":
    main()
