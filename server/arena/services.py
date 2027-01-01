"""Application core shared by the API and the CLI: play matches, keep ratings, list results."""

from __future__ import annotations

import itertools
import secrets
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from arena import engine
from arena.config import Settings
from arena.db import BotRecord, Database, MatchRecord
from arena.ratings import START_RATING, elo_update
from arena.registry import AvatarInfo, BotInfo, MapInfo, discover_avatars, discover_bots, discover_maps


class ArenaError(ValueError):
    """A request that cannot be served as asked (unknown bot, map, avatar...)."""


class ArenaBusy(RuntimeError):
    """All match slots are in use; try again shortly."""


@dataclass(frozen=True)
class Standing:
    bot: BotInfo
    rating: float
    games: int
    wins: int
    losses: int
    draws: int


class Arena:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self._slots = threading.BoundedSemaphore(settings.max_concurrent_matches)

    # Catalog: read from disk on every call so new bots, maps and uploads show up at once.

    def bots(self) -> dict[str, BotInfo]:
        return discover_bots(self.settings)[0]

    def maps(self) -> dict[str, MapInfo]:
        return discover_maps(self.settings)

    def avatars(self) -> dict[str, AvatarInfo]:
        return discover_avatars(self.settings)

    def bot(self, name: str) -> BotInfo:
        bot = self.bots().get(name)
        if bot is None:
            raise ArenaError(f"unknown bot {name!r}")
        return bot

    # Matches -------------------------------------------------------------------

    def play(
        self,
        bot_a: str,
        bot_b: str,
        map_slug: str,
        *,
        seed: int | None = None,
        avatar_a: str | None = None,
        avatar_b: str | None = None,
        rated: bool = True,
        turn_ms: int | None = None,
        max_turns: int | None = None,
        wait: bool = True,
    ) -> MatchRecord:
        """Runs a match and records it. With wait=False, raises ArenaBusy instead of queueing."""
        bots = (self.bot(bot_a), self.bot(bot_b))
        game_map = self.maps().get(map_slug)
        if game_map is None:
            raise ArenaError(f"unknown map {map_slug!r}")
        known_avatars = self.avatars()
        avatars = (avatar_a or bots[0].avatar, avatar_b or bots[1].avatar)
        for avatar in avatars:
            if avatar not in known_avatars:
                raise ArenaError(f"unknown avatar {avatar!r}")
        seed = secrets.randbelow(2**31) if seed is None else seed
        match_id = uuid.uuid4().hex

        if not self._slots.acquire(blocking=wait):
            raise ArenaBusy("the arena is busy running other matches; try again in a moment")
        try:
            result = engine.run_match(
                self.settings,
                bots,
                game_map,
                match_id=match_id,
                seed=seed,
                avatars=avatars,
                turn_ms=turn_ms,
                max_turns=max_turns,
            )
        finally:
            self._slots.release()

        record = MatchRecord(
            id=match_id,
            map_slug=map_slug,
            bot_a=bot_a,
            bot_b=bot_b,
            avatar_a=avatars[0],
            avatar_b=avatars[1],
            seed=seed,
            rated=rated and bot_a != bot_b,
            winner=result.winner,
            reason=result.reason,
            score_a=result.scores[0],
            score_b=result.scores[1],
            turns=result.turns,
            faults=result.faults,
        )
        with self.db.session() as session:
            if record.rated:
                record.rating_delta = self._apply_rating(session, record)
            session.add(record)
        return record

    @staticmethod
    def _apply_rating(session: Session, record: MatchRecord) -> float:
        """Updates both bots' Elo and win/loss counts; returns bot A's rating change."""
        a = session.get(BotRecord, record.bot_a) or BotRecord(name=record.bot_a, rating=START_RATING)
        b = session.get(BotRecord, record.bot_b) or BotRecord(name=record.bot_b, rating=START_RATING)
        for bot in (a, b):
            bot.games = (bot.games or 0) + 1
            bot.wins, bot.losses, bot.draws = bot.wins or 0, bot.losses or 0, bot.draws or 0
        if record.winner is None:
            a.draws += 1
            b.draws += 1
        else:
            winner, loser = (a, b) if record.winner == 0 else (b, a)
            winner.wins += 1
            loser.losses += 1
        new_a, new_b = elo_update(a.rating, b.rating, record.winner)
        delta = new_a - a.rating
        a.rating, b.rating = new_a, new_b
        session.add_all([a, b])
        return delta

    def round_robin(
        self, bot_names: list[str], map_slugs: list[str], *, seed: int = 1, max_turns: int | None = None
    ) -> list[MatchRecord]:
        """Every pair plays every map from both sides, so neither start position is favoured."""
        records = []
        for a, b in itertools.combinations(bot_names, 2):
            for map_slug in map_slugs:
                for first, second in ((a, b), (b, a)):
                    records.append(self.play(first, second, map_slug, seed=seed, max_turns=max_turns))
        return records

    def recent_matches(self, limit: int = 20, bot: str | None = None) -> list[MatchRecord]:
        query = select(MatchRecord).order_by(MatchRecord.created_at.desc()).limit(limit)
        if bot:
            query = query.where(or_(MatchRecord.bot_a == bot, MatchRecord.bot_b == bot))
        with self.db.session() as session:
            return list(session.scalars(query))

    def get_match(self, match_id: str) -> MatchRecord:
        with self.db.session() as session:
            record = session.get(MatchRecord, match_id)
        if record is None:
            raise ArenaError(f"unknown match {match_id!r}")
        return record

    def bot_stats(self, name: str) -> dict[str, Any]:
        """Aggregated statistics for one bot, computed from the matches table."""
        games = 0
        wins = 0
        losses = 0
        draws = 0
        score_sum = 0
        total_faults = 0
        fault_counts: dict[str, int] = {}
        per_map: dict[str, dict[str, Any]] = {}

        with self.db.session() as session:
            matches = list(
                session.scalars(
                    select(MatchRecord).where((MatchRecord.bot_a == name) | (MatchRecord.bot_b == name))
                )
            )

        for match in matches:
            is_a = match.bot_a == name
            bot_index = 0 if is_a else 1
            score = match.score_a if is_a else match.score_b
            games += 1
            score_sum += score
            if match.winner is None:
                draws += 1
            elif match.winner == bot_index:
                wins += 1
            else:
                losses += 1

            entry = per_map.setdefault(
                match.map_slug,
                {"games": 0, "wins": 0, "losses": 0, "draws": 0, "score_sum": 0, "faults": {}},
            )
            entry["games"] += 1
            entry["score_sum"] += score
            if match.winner is None:
                entry["draws"] += 1
            elif match.winner == bot_index:
                entry["wins"] += 1
            else:
                entry["losses"] += 1

            for fault in match.faults or []:
                if fault.get("player") != bot_index:
                    continue
                kind = str(fault.get("kind", "unknown"))
                fault_counts[kind] = fault_counts.get(kind, 0) + 1
                entry["faults"][kind] = entry["faults"].get(kind, 0) + 1
                total_faults += 1

        win_rate_per_map: dict[str, float] = {}
        by_map: list[dict[str, Any]] = []
        for map_slug, entry in per_map.items():
            map_games = entry["games"]
            map_wins = entry["wins"]
            rate = map_wins / map_games if map_games else 0.0
            win_rate_per_map[map_slug] = rate
            average = entry["score_sum"] / map_games if map_games else 0.0
            by_map.append(
                {
                    "map": map_slug,
                    "games": map_games,
                    "wins": map_wins,
                    "losses": entry["losses"],
                    "draws": entry["draws"],
                    "win_rate": rate,
                    "average_final_score": average,
                    "average_score": average,
                }
            )

        average_final_score = score_sum / games if games else 0.0
        overall_win_rate = wins / games if games else 0.0
        return {
            "name": name,
            "games": games,
            "wins": wins,
            "losses": losses,
            "draws": draws,
            "win_rate": overall_win_rate,
            "win_rate_overall": overall_win_rate,
            "win_rate_per_map": win_rate_per_map,
            "win_rate_by_map": win_rate_per_map,
            "win_rates_by_map": win_rate_per_map,
            "by_map": by_map,
            "maps": by_map,
            "per_map": by_map,
            "map_stats": by_map,
            "average_final_score": average_final_score,
            "average_score": average_final_score,
            "avg_final_score": average_final_score,
            "avg_score": average_final_score,
            "fault_counts": fault_counts,
            "faults": fault_counts,
            "fault_count": total_faults,
            "total_faults": total_faults,
        }

    def leaderboard(self) -> list[Standing]:
        """Every known bot, rated or not, best rating first."""
        with self.db.session() as session:
            rows = {r.name: r for r in session.scalars(select(BotRecord))}
        standings = []
        for name, bot in self.bots().items():
            row = rows.get(name)
            standings.append(
                Standing(
                    bot,
                    row.rating if row else START_RATING,
                    row.games if row else 0,
                    row.wins if row else 0,
                    row.losses if row else 0,
                    row.draws if row else 0,
                )
            )
        return sorted(standings, key=lambda s: (-s.rating, -s.games, s.bot.name))
