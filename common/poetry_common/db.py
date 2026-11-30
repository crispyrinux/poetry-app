from __future__ import annotations

import time
import hashlib
from collections.abc import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite"):
        # SQLite dipakai untuk unit test lokal; deployment kelompok memakai MySQL.
        options = {"connect_args": {"check_same_thread": False}, "future": True}
        if database_url.endswith(":memory:"):
            options["poolclass"] = StaticPool
        return create_engine(database_url, **options)

    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def wait_for_database(engine: Engine, attempts: int = 30, delay: float = 2.0) -> None:
    last_error: Exception | None = None
    for _ in range(attempts):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except Exception as exc:  # database may still be starting
            last_error = exc
            time.sleep(delay)
    raise RuntimeError("Database belum siap setelah beberapa percobaan.") from last_error


def init_database(engine: Engine, base: type[DeclarativeBase]) -> None:
    wait_for_database(engine)

    if engine.dialect.name == "mysql":
        # API, worker, dan outbox publisher dapat start bersamaan dan memakai
        # schema yang sama. Named lock mencegah dua proses menjalankan DDL
        # create_all pada waktu yang sama saat first boot.
        lock_source = str(engine.url).encode("utf-8")
        lock_name = "social-poetry-schema-" + hashlib.sha1(lock_source).hexdigest()[:32]
        with engine.connect() as connection:
            acquired = connection.execute(
                text("SELECT GET_LOCK(:lock_name, 120)"),
                {"lock_name": lock_name},
            ).scalar()
            if acquired != 1:
                raise RuntimeError("Tidak berhasil memperoleh lock inisialisasi database.")
            try:
                base.metadata.create_all(bind=connection)
            finally:
                connection.execute(
                    text("SELECT RELEASE_LOCK(:lock_name)"),
                    {"lock_name": lock_name},
                )
        return

    base.metadata.create_all(bind=engine)


def session_dependency(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = factory()
    try:
        yield session
    finally:
        session.close()
