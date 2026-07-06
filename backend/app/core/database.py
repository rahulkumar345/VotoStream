"""SQLAlchemy database engine and session management."""

import structlog
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = structlog.get_logger(__name__)

# Will be initialized in create_app
_engine = None
_SessionLocal = None


class Base(DeclarativeBase):
    """Declarative base for all SQLAlchemy models."""
    pass


def init_db(database_url: str, echo: bool = False):
    """Initialize the database engine and session factory.

    Called once during app startup from the Flask app factory.

    Args:
        database_url: SQLAlchemy database connection string
        echo: If True, log all SQL statements
    """
    try:
        global _engine, _SessionLocal
        _engine = create_engine(
            database_url,
            pool_size=20,
            max_overflow=10,
            pool_pre_ping=True,
            echo=echo,
        )
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
        logger.info("database.init_db.success", database_url=database_url)
    except Exception as unexpected_error:
        logger.error("database.init_db.failed",
                     error=str(unexpected_error), database_url=database_url)
        raise


def get_session() -> Session:
    """Create a new database session.

    Usage:
        with get_session() as session:
            session.query(...)

    Returns:
        A new SQLAlchemy Session instance

    Raises:
        RuntimeError: If database has not been initialized
    """
    if _SessionLocal is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _SessionLocal()


def create_tables():
    """Create all tables defined by models inheriting from Base.

    Used during development and testing. In production, use Alembic migrations.
    """
    try:
        if _engine is None:
            raise RuntimeError("Database not initialized. Call init_db() first.")
        Base.metadata.create_all(bind=_engine)
        logger.info("database.create_tables.success")
    except Exception as unexpected_error:
        logger.error("database.create_tables.failed", error=str(unexpected_error))
        raise


def drop_tables():
    """Drop all tables. Only used in testing."""
    try:
        if _engine is None:
            raise RuntimeError("Database not initialized. Call init_db() first.")
        Base.metadata.drop_all(bind=_engine)
        logger.info("database.drop_tables.success")
    except Exception as unexpected_error:
        logger.error("database.drop_tables.failed", error=str(unexpected_error))
        raise
