from collections.abc import Generator
from pathlib import Path
import os
from server.config import PRODUCTION

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


DATABASE_URL = f"sqlite:///{Path(__file__).resolve().parent / 'securefix.db'}"

if PRODUCTION:
    DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
elif os.getenv("SECUREFIX_LOCAL_DB"):
    DATABASE_URL = "sqlite:///" + str(Path(os.environ["SECUREFIX_LOCAL_DB"]).resolve())

engine = create_engine(
    DATABASE_URL,
    connect_args={} if PRODUCTION else {"check_same_thread": False},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """Provide one database session per request and always close it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
