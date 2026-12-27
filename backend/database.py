from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings


def normalize_database_url(url: str) -> str:
    scheme, separator, remainder = url.partition("://")
    if separator and scheme.lower().split("+", 1)[0] in {"postgres", "postgresql"}:
        return "postgresql+psycopg2://" + remainder
    return url


def _make_engine():
    url = normalize_database_url(settings.DATABASE_URL)
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


engine = _make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
