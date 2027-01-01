"""The kept pickups (:mod:`ontheclock.waivers.record`), one row per account, league, season
and week: sealed, bounded and deleted as the kept lineup advice is
(:mod:`ontheclock.lineups.record_store`), in a file of their own."""

from __future__ import annotations

from datetime import date, datetime

from ontheclock.lineups.record import Man
from ontheclock.lineups.record_store import WeekStore
from ontheclock.waivers.record import KeptPickups, Look, Pickup, Seen, seen_week

PICKUP_FILE = "pickup_record.sqlite3"


class PickupStore(WeekStore[KeptPickups]):
    label = "pickup-record"

    def keep(
        self,
        account: str,
        platform: str,
        league_id: str,
        season: int,
        week: int,
        seen: Seen,
        now: datetime,
        today: date,
    ) -> None:
        """Keep what an answer for this person's own team advises."""
        self.update(
            account,
            platform,
            league_id,
            season,
            week,
            lambda kept: seen_week(kept, seen, now),
            today,
        )

    def _read(self, data: dict[str, object]) -> KeptPickups:
        return KeptPickups(
            team_id=str(data["team_id"]),
            main=_look(data["main"]),  # type: ignore[arg-type]
            sunday=_look(data["sunday"]),  # type: ignore[arg-type]
            roster=tuple(data["roster"]),  # type: ignore[arg-type]
            made=tuple(data["made"]),  # type: ignore[arg-type]
            runs=_time(data["runs"]),  # type: ignore[arg-type]
            seen=_time(data["seen"]),  # type: ignore[arg-type]
        )


def _time(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _look(data: dict[str, object] | None) -> Look | None:
    if data is None:
        return None
    pickups = tuple(
        Pickup(
            add=Man(**p["add"]),
            drop=None if p["drop"] is None else Man(**p["drop"]),
            gain=p["gain"],
            bid=p["bid"],
        )
        for p in data["pickups"]  # type: ignore[attr-defined]
    )
    return Look(pickups, datetime.fromisoformat(str(data["seen"])))
