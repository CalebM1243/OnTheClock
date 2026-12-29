"""Settings and facts that must reach the waiver, lineup and trade pages (issue #846).

Each test was found by breaking one line of the wiring and seeing every other test pass;
each fails with its break. The words and numbers asserted are what the page shows."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.mapping import nfl_team
from ontheclock.api import waivers as waiver_api
from ontheclock.api.waivers import get_espn_store_of
from ontheclock.league_copies import Copy, Kind
from ontheclock.waivers.elimination import league_advice
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.espn_news import News
from ontheclock.waivers.matchup import WeekLines
from ontheclock.waivers.service import WaiverService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import league as _sleeper_league  # noqa: F401
from tests.unit.test_espn_sleeper_word import VISIT, _games, _player, _raw
from tests.unit.test_lineup_api import _api as _lineup_api
from tests.unit.test_lineup_api import _matchups
from tests.unit.test_trades_api import LEAGUE, ROUTE, league  # noqa: F401
from tests.unit.test_waiver_guillotine_bids import _full_league, _quiet_app, _Seeds

# ------------------------------------------------------------------ the season's end


@pytest.mark.parametrize(("final", "moves"), [(16, 0), (17, 1)])
def test_an_espn_league_is_over_after_its_final_week_and_not_before(final: int, moves: int) -> None:
    raw = _raw(period=17, finalScoringPeriod=final)
    raw["players"] = [*raw["players"], _player(9, 25.0)]
    advice = espn_advice(EspnWaiverSnapshot.model_validate(raw), VISIT, _games(), None)
    assert len(advice.moves) == moves


# ------------------------------------------------- a kept ESPN guillotine league, week 18

SEEDED = "1"
CALLER = "me"


def _app_with_seeds(known: frozenset[str] | None) -> tuple[Any, _Seeds, EspnWaiverSnapshot, str]:
    snapshot = _full_league(period=18)
    club = nfl_team(next(p for p in snapshot.players if p.id == 900).pro_team_id)
    assert club is not None
    app = _quiet_app()
    lines = _Seeds()
    lines.known = known
    app.state.game_lines = lines
    return app, lines, snapshot, club


def _adds(app: Any) -> list[str]:
    kept = get_espn_store_of(app).get(CALLER, SEEDED)
    assert kept is not None
    return [m.add.player_id for m in kept.advice.moves]


def test_a_restored_read_rests_the_teams_with_a_settled_seed() -> None:
    app, _, snapshot, club = _app_with_seeds(None)
    payload = snapshot.model_dump_json(by_alias=True).encode()
    copy = Copy(Kind.WAIVERS, SEEDED, VISIT, payload)

    async def restore() -> None:
        (await waiver_api.restore_waivers(app, CALLER, copy, 0.0))()

    with TestClient(app):
        asyncio.run(restore())
        assert "900" in _adds(app)  # nobody's seed is settled yet
        app.state.game_lines.known = frozenset({club})
        asyncio.run(restore())
        assert "900" not in _adds(app)


def test_a_news_refresh_keeps_the_rested_teams_out_of_the_bids() -> None:
    app, lines, snapshot, _ = _app_with_seeds(frozenset({club_of_900()}))
    news = News(False, {}, VISIT, _index())
    with TestClient(app):
        store = get_espn_store_of(app)
        store.put(
            CALLER, SEEDED, 2026, league_advice(snapshot, VISIT), VISIT,
            upload=snapshot.model_dump_json(by_alias=True).encode(), snapshot=snapshot,
        )  # fmt: skip
        assert "900" in _adds(app)  # worked out before the seeds were
        assert asyncio.run(waiver_api._refreshed(app, CALLER, SEEDED, news, lines)) is not None
        assert "900" not in _adds(app)


def club_of_900() -> str:
    club = nfl_team(next(p for p in _full_league(period=18).players if p.id == 900).pro_team_id)
    assert club is not None
    return club


def _index() -> Any:
    from ontheclock.adapters.espn.players import SleeperIndex

    return SleeperIndex.from_payload({})


class _Started(_Seeds):
    """Some game has started since the read; none of the league's clubs."""

    async def week(self, season: int, week: int) -> WeekLines | None:
        return WeekLines({}, VISIT)

    def now(self) -> datetime:
        return VISIT


def test_a_kickoff_works_the_kept_bids_out_again_with_the_rested_teams() -> None:
    snapshot = _full_league(period=18)
    app = _quiet_app()
    lines = _Started()
    lines.known = frozenset({club_of_900()})
    app.state.game_lines = lines
    with TestClient(app):
        store = get_espn_store_of(app)
        store.put(
            CALLER, SEEDED, 2026, league_advice(snapshot, VISIT), VISIT,
            snapshot=snapshot, started=frozenset({"someone"}),
        )  # fmt: skip
        kept = store.get(CALLER, SEEDED)
        assert kept is not None
        assert "900" in [m.add.player_id for m in kept.advice.moves]
        answer = asyncio.run(waiver_api._kept_answer(app, CALLER, kept, lines))
        again = store.get(CALLER, SEEDED)
        assert again is not None
        # Kept, so the next look needn't work it out again.
        assert again.inputs.settled == lines.known
    assert "900" not in [m.add.player_id for m in answer.moves]


# ------------------------------------------------------------- kicker and defense values


def test_a_restored_read_keeps_the_kicker_and_defense_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def corrected(*args: object) -> dict[str, float]:
        return {"900": 7.5}

    monkeypatch.setattr(waiver_api, "_corrected", corrected)
    app, _, snapshot, _ = _app_with_seeds(None)
    copy = Copy(Kind.WAIVERS, SEEDED, VISIT, snapshot.model_dump_json(by_alias=True).encode())

    async def restore() -> None:
        (await waiver_api.restore_waivers(app, CALLER, copy, 0.0))()

    with TestClient(app):
        asyncio.run(restore())
        kept = get_espn_store_of(app).get(CALLER, SEEDED)
    assert kept is not None
    assert kept.inputs.corrected == {"900": 7.5}  # the next kickoff works the page out from them


def test_the_values_read_with_the_first_upload_stay_for_the_later_looks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Any] = []
    real = league_advice

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.append(args[5])  # the corrected kicker and defense values
        return real(*args, **kwargs)

    async def corrected(*args: object) -> dict[str, float]:
        return {"900": 7.5}

    monkeypatch.setattr(waiver_api, "league_advice", spy)
    monkeypatch.setattr(waiver_api, "_corrected", corrected)
    snapshot = _full_league()
    app = _quiet_app()
    lines = _Started()
    with TestClient(app) as api:
        app.state.game_lines = lines
        sent = api.post(
            "/api/v1/espn/leagues/1/waivers",
            content=snapshot.model_dump_json(by_alias=True),
        )
        assert sent.status_code == 200, sent.text
        store = get_espn_store_of(app)
        [caller] = store._by_caller
        kept = store.get(caller, "1")
        assert kept is not None
        # A kickoff the kept read has not seen: the page is worked out again from the
        # numbers it kept, not from none (nothing asks Sleeper again on this path).
        store.refreshed(caller, kept, kept.advice, frozenset({"x"}), kept.inputs)
        again = store.get(caller, "1")
        assert again is not None
        asyncio.run(waiver_api._kept_answer(app, caller, again, lines))
    assert seen[0] == {"900": 7.5}
    assert seen[-1] == {"900": 7.5}
    assert len(seen) == 2


# ----------------------------------------------------------------- the Lineup tab


def test_the_lineup_page_says_when_its_numbers_are_the_stand_in(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = WaiverService.league_players

    async def own(self: WaiverService, *args: Any, **kwargs: Any) -> Any:
        *rest, _source = await real(self, *args, **kwargs)
        return (*rest, "own")

    monkeypatch.setattr(WaiverService, "league_players", own)
    league.responses[f"/league/{LEAGUE}/matchups/9"] = _matchups(
        ["q1", "r1", "w1", "0"], ["q2", "r2", "w2", "0"]
    )
    with _lineup_api() as api:
        body = api.get(f"{ROUTE}/lineup", params={"user": "me_user"}).json()
    assert body["weeklySource"] == "own"


# -------------------------------------------------------------------- the trade page


def test_a_taxi_player_is_not_one_who_can_start(league: FakeSleeperAPI) -> None:  # noqa: F811
    rosters = league.responses[f"/league/{LEAGUE}/rosters"]
    rosters[1] = {**rosters[1], "players": ["q2", "r2", "w2"], "taxi": ["w2"], "reserve": []}
    with _lineup_api() as api:
        body = api.get(f"{ROUTE}/trade-league", params={"user": "me_user"}).json()
    theirs = body["teams"][1]
    assert theirs["reserve"] == ["w2"]
    assert theirs["players"][-1]["playerId"] == "w2"
