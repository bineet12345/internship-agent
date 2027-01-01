import logging
from contextlib import contextmanager

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_config

log = logging.getLogger(__name__)
_url = get_config().db_url
_sqlite = _url.startswith("sqlite")
engine = create_engine(_url, connect_args={"check_same_thread": False, "timeout": 30} if _sqlite else {})

if _sqlite:
    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db():
    """Create missing tables, then add any column a newer version introduced. Never drops data."""
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    log.info("Adding column %s.%s", table.name, col.name)
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col.type.compile(engine.dialect)}'))


def get_db():
    with SessionLocal() as s:
        yield s


@contextmanager
def session():
    with SessionLocal() as s:
        yield s
        s.commit()
