from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


settings = get_settings()

engine = create_engine(
    settings.sqlalchemy_url,
    connect_args={"check_same_thread": False} if settings.database_url.startswith("sqlite") else {},
    pool_pre_ping=True,
    hide_parameters=True,  # Keep customer text out of error messages and logs.
    **({"pool_size": 5, "max_overflow": 5, "pool_recycle": 1800} if not settings.database_url.startswith("sqlite") else {}),
)

SessionLocal = sessionmaker(
    bind=engine,
    class_=Session,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db():
    """Provide one SQLAlchemy session per request."""

    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
