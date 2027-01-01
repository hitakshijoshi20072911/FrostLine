"""Database models. SQLite by default; set FROSTLINE_DATABASE_URL for Postgres.

Bots and maps are not stored here (they live in the repo folders); the database
only remembers what happened: matches played and the ratings they produced.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Engine, Float, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from arena.ratings import START_RATING


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class BotRecord(Base):
    __tablename__ = "bot_ratings"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    rating: Mapped[float] = mapped_column(Float, default=START_RATING)
    games: Mapped[int] = mapped_column(Integer, default=0)
    wins: Mapped[int] = mapped_column(Integer, default=0)
    losses: Mapped[int] = mapped_column(Integer, default=0)
    draws: Mapped[int] = mapped_column(Integer, default=0)


class MatchRecord(Base):
    __tablename__ = "matches"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
    map_slug: Mapped[str] = mapped_column(String(64))
    bot_a: Mapped[str] = mapped_column(String(32), index=True)
    bot_b: Mapped[str] = mapped_column(String(32), index=True)
    avatar_a: Mapped[str] = mapped_column(String(96))
    avatar_b: Mapped[str] = mapped_column(String(96))
    seed: Mapped[int] = mapped_column(Integer)
    rated: Mapped[bool] = mapped_column(default=True)
    winner: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(String(16))
    score_a: Mapped[int] = mapped_column(Integer)
    score_b: Mapped[int] = mapped_column(Integer)
    turns: Mapped[int] = mapped_column(Integer)
    faults: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    rating_delta: Mapped[float] = mapped_column(Float, default=0.0)  # change for bot A; B got the opposite

class RatingHistoryRecord(Base):
    __tablename__ = "rating_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_name: Mapped[str] = mapped_column(String(32), index=True)
    match_id: Mapped[str] = mapped_column(String(32))
    rating: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        index=True,
    )

class Database:
    def __init__(self, url: str) -> None:
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(url, connect_args=connect_args)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """A session that commits on success and rolls back on error."""
        session = self._sessions()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
