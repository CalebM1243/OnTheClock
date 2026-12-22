"""The turn from one season to the next, on set dates: which season a draft is advised
for, and what stands in while it has no projections."""

from __future__ import annotations

from datetime import date

import pytest

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.recommend.live import AdviceUnavailableError
from ontheclock.sessions.advice import (
    WHOLE_BOARD,
    AdviceService,
    ProjectionStore,
    ProjectionsUnavailableError,
    draft_season,
)
from tests.unit.test_sessions_advice import QUICK, Followed, Odds, made_up_rows, unprojected


def projected(season: str, players: int = 40) -> list[SleeperStatRow]:
    return made_up_rows(players, season=season)


class Seasons:
    """A platform with its own answer for each season; a season not listed is an error."""

    def __init__(self, **rows: list[SleeperStatRow]) -> None:
        self.rows = {season.removeprefix("s"): value for season, value in rows.items()}
        self.calls: list[str] = []

    async def fetch(self, season: str) -> list[SleeperStatRow]:
        self.calls.append(season)
        if season not in self.rows:
            raise ConnectionError("no such season")
        return self.rows[season]


def on(today: date, platform: Seasons) -> AdviceService:
    store = ProjectionStore(platform.fetch, QUICK)
    return AdviceService(store, Odds().service, QUICK, today=lambda: today)


@pytest.mark.parametrize(
    ("today", "season"),
    [
        (date(2026, 9, 1), "2026"),
        (date(2026, 12, 31), "2027"),  # the 2026 season is ending: drafts are 2027's
        (date(2027, 1, 10), "2027"),
        (date(2027, 3, 1), "2027"),  # not 2028: no draft is held for it yet
        (date(2027, 8, 20), "2027"),
        (date(2027, 9, 14), "2027"),  # week 1
        (date(2027, 10, 1), "2028"),
    ],
)
async def test_the_season_drafts_are_held_for(today: date, season: str) -> None:
    assert draft_season(today) == season
    service = on(today, Seasons())
    try:
        assert service.upcoming_season() == season
    finally:
        await service.close()


@pytest.mark.parametrize("today", [date(2027, 3, 1), date(2027, 6, 15), date(2027, 8, 31)])
async def test_last_season_stands_in_until_this_one_is_projected(today: date) -> None:
    """A draft held in February 2027 stood in on 2026; in March it was refused."""
    platform = Seasons(s2026=projected("2026"), s2027=unprojected("2027"))
    service = on(today, platform)
    try:
        used = (await service.advice(Followed().session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2026", "2027")
        inputs = await service.season_inputs()  # the board and keepers, with no draft
        assert inputs.payload.season == "2026"
    finally:
        await service.close()


async def test_a_season_under_way_never_borrows_last_years_numbers() -> None:
    platform = Seasons(s2026=projected("2026"), s2027=unprojected("2027"))
    service = on(date(2027, 9, 14), platform)
    try:
        with pytest.raises(AdviceUnavailableError, match="no projections for the 2027 season"):
            await service.advice(Followed().session, "m1")
        assert platform.calls == ["2027"]
    finally:
        await service.close()


async def test_a_first_batch_of_projections_does_not_replace_last_seasons_board() -> None:
    platform = Seasons(s2026=projected("2026", 60), s2027=projected("2027", 12))
    service = on(date(2027, 4, 1), platform)
    try:
        used = (await service.advice(Followed().session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2026", "2027")
    finally:
        await service.close()


async def test_a_whole_board_is_used_without_reading_last_season() -> None:
    platform = Seasons(s2027=projected("2027", WHOLE_BOARD))
    service = on(date(2027, 8, 20), platform)
    try:
        used = (await service.advice(Followed().session, "m1")).projections
        assert (used.season, used.stands_in_for) == ("2027", None)
        assert platform.calls == ["2027"]
    finally:
        await service.close()


async def test_nothing_to_stand_in_is_said_plainly() -> None:
    nothing = Seasons(s2026=unprojected("2026"), s2027=unprojected("2027"))
    service = on(date(2027, 5, 1), nothing)
    try:
        with pytest.raises(AdviceUnavailableError, match="nor for 2026 to stand in"):
            await service.advice(Followed().session, "m1")
    finally:
        await service.close()
    unreadable = Seasons(s2027=unprojected("2027"))
    service = on(date(2027, 5, 1), unreadable)
    try:
        with pytest.raises(ProjectionsUnavailableError, match="2026 could not be read"):
            await service.advice(Followed().session, "m1")
    finally:
        await service.close()
