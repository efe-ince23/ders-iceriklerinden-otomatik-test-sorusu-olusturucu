"""Database initialization helper."""

from app.db import models  # noqa: F401
from app.db.session import Base, engine


def init_db() -> None:
    """Create all database tables if they do not exist."""
    Base.metadata.create_all(bind=engine)


if __name__ == "__main__":
    init_db()
    print("Database tables initialized successfully.")
