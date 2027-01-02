from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import Settings


class Base(DeclarativeBase):
    pass


class Database:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(database_url, connect_args=connect_args, future=True)
        self.session_factory = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False, class_=Session
        )

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    def migrate(self) -> None:
        from app.migrations import upgrade_database

        upgrade_database(self.database_url)

    def dispose(self) -> None:
        self.engine.dispose()

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()


_database: Database | None = None


def configure_database(settings: Settings) -> Database:
    global _database
    if _database is not None:
        _database.dispose()
    _database = Database(settings.sqlalchemy_database_url)
    return _database


def get_database() -> Database:
    if _database is None:
        raise RuntimeError("Database has not been configured")
    return _database


def get_db() -> Iterator[Session]:
    database = get_database()
    session = database.session_factory()
    try:
        yield session
    finally:
        session.close()
