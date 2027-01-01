"""Request and response models for the HTTP API (also drive the OpenAPI docs at /docs)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from arena.db import MatchRecord
from arena.registry import AvatarInfo, MapInfo
from arena.services import Standing


class HealthOut(BaseModel):
    status: str
    engine: str | None = Field(description="Engine version, or null if the engine is not built")
    bots: int
    maps: int
    avatars: int
    uploads_enabled: bool


class BotOut(BaseModel):
    name: str
    display_name: str
    author: str
    language: str
    description: str
    category: str
    avatar: str
    avatar_url: str
    available: bool
    unavailable_reason: str | None
    rating: float
    games: int
    wins: int
    losses: int
    draws: int
    rating_history: list[float]

    @classmethod
    def from_standing(cls, s: Standing) -> BotOut:
        b = s.bot
        return cls(
            name=b.name,
            display_name=b.display_name,
            author=b.author,
            language=b.language,
            description=b.description,
            category=b.category,
            avatar=b.avatar,
            avatar_url=f"/assets/avatars/{b.avatar}.png",
            available=b.available,
            unavailable_reason=b.unavailable_reason,
            rating=round(s.rating, 1),
            games=s.games,
            wins=s.wins,
            losses=s.losses,
            draws=s.draws,
            rating_history=s.rating_history,
        )
        


class MapOut(BaseModel):
    slug: str
    name: str
    author: str
    description: str
    width: int
    height: int
    rows: list[str]

    @classmethod
    def from_info(cls, m: MapInfo) -> MapOut:
        return cls(
            slug=m.slug,
            name=m.name,
            author=m.author,
            description=m.description,
            width=m.width,
            height=m.height,
            rows=m.rows,
        )


class AvatarOut(BaseModel):
    id: str
    name: str
    kind: str
    url: str

    @classmethod
    def from_info(cls, a: AvatarInfo) -> AvatarOut:
        return cls(id=a.id, name=a.name, kind=a.kind, url=a.url)


class MatchCreate(BaseModel):
    bot_a: str
    bot_b: str
    map: str
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1, description="Random if omitted")
    avatar_a: str | None = Field(default=None, description="Avatar id; defaults to the bot's own")
    avatar_b: str | None = None
    rated: bool = True


class MatchOut(BaseModel):
    id: str
    created_at: datetime
    map: str
    bot_a: str
    bot_b: str
    avatar_a: str
    avatar_b: str
    seed: int
    rated: bool
    winner: int | None
    reason: str
    scores: list[int]
    turns: int
    faults: list[dict[str, Any]]
    rating_delta: float
    replay_url: str

    @classmethod
    def from_record(cls, r: MatchRecord) -> MatchOut:
        return cls(
            id=r.id,
            created_at=r.created_at,
            map=r.map_slug,
            bot_a=r.bot_a,
            bot_b=r.bot_b,
            avatar_a=r.avatar_a,
            avatar_b=r.avatar_b,
            seed=r.seed,
            rated=r.rated,
            winner=r.winner,
            reason=r.reason,
            scores=[r.score_a, r.score_b],
            turns=r.turns,
            faults=r.faults,
            rating_delta=round(r.rating_delta, 1),
            replay_url=f"/api/matches/{r.id}/replay",
        )
