from collections.abc import Iterator

from sqlalchemy.orm import Session

from relay.db import get_sessionmaker


def get_db() -> Iterator[Session]:
    """One session per request; routes commit explicitly."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
