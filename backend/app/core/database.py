from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()
# Neon drops idle clients; keep the pool small and recycle before the proxy does.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5 if settings.lightweight else 8,
    max_overflow=5 if settings.lightweight else 10,
    pool_recycle=280,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
