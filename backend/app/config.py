import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Base configuration loaded from environment variables."""

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql://votestream:votestream_dev@localhost:5432/votestream",
    )
    SQLALCHEMY_ECHO: bool = False

    # Redis
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # JWT
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "change-me-in-production")
    JWT_ACCESS_TOKEN_EXPIRES_MINUTES: int = int(
        os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES", "60")
    )

    # Rate Limiting
    RATE_LIMIT_VOTES_PER_MINUTE: int = int(
        os.getenv("RATE_LIMIT_VOTES_PER_MINUTE", "10")
    )

    # Flush Worker
    FLUSH_INTERVAL_SECONDS: int = int(os.getenv("FLUSH_INTERVAL_SECONDS", "5"))

    # CORS
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:5173")

    # Load Testing
    LOAD_TEST_SECRET: str = os.getenv("LOAD_TEST_SECRET", "votestream-loadtest-secret")


class TestConfig(Config):
    """Overrides for test environment."""

    DATABASE_URL = "sqlite:///test.db"
    SQLALCHEMY_ECHO = False
    JWT_SECRET_KEY = "test-secret-key"
    RATE_LIMIT_VOTES_PER_MINUTE = 100
    FLUSH_INTERVAL_SECONDS = 1
