"""Apply Alembic migrations as the MVS-Index role."""

from alembic import command
from alembic.config import Config

from mvs_index.db.urls import as_sync_url
from mvs_index.settings import get_settings


def migrate() -> None:
    settings = get_settings()
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", as_sync_url(settings.database_url))
    command.upgrade(config, "head")


def main() -> None:
    migrate()


if __name__ == "__main__":
    main()
