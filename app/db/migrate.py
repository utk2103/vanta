from __future__ import annotations

from alembic.config import Config
from sqlalchemy import inspect

from alembic import command
from app.config import PROJECT_ROOT, get_config
from app.db.session import make_engine


def init_db() -> None:
    """`alembic upgrade head` against get_config().database_url, independent of the cwd.
    A DB built by Base.metadata.create_all (no alembic_version table) is stamped at head instead."""
    cfg = Config()  # no ini file: alembic's fileConfig would disable the app's loggers
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    engine = make_engine(get_config().database_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    if "jobs" in tables and "alembic_version" not in tables:
        command.stamp(cfg, "head")
    else:
        command.upgrade(cfg, "head")
