"""Who of the free players can be added now, who only claimed (issue #719), and what
the Waivers page does with it on a Sunday."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.addable import (
    WEEK_TURNED,
    Add,
    add_now_first,
    day_digit,
    espn_addable,
    espn_claim_runs,
    last_run,
    last_week_adds_matter,
    last_week_moves_matter,
    look_again,
    moves_matter,
    sleeper_addable,
    sleeper_claim_runs,
)
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.live import SMALL_MOVES_HELPER, LiveAdvice, LivePlayer, advise
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waiver_stream import _with_defenses
from tests.unit.test_api_waivers import LEAGUE, PROJECTED, ROUTE, _api, _row, league  # noqa: F401

EASTERN = ZoneInfo("America/New_York")


def at(day: str, clock: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=EASTERN)


def ms(when: datetime) -> int:
    return int(when.timestamp() * 1000)


def lines(**kickoffs: datetime) -> WeekLines:
    games = {team: Game(None, None, True, k) for team, k in kickoffs.items()}
    return WeekLines(games, at("2027-10-01", "08:00"))


SUNDAY = at("2027-10-03", "11:30")
LAST_WEEK = lines(KC=at("2027-09-26", "13:00"), BUF=at("2027-09-26", "13:00"))
THIS_WEEK = lines(
    KC=at("2027-09-30", "20:15"),  # Thursday
    BUF=at("2027-10-03", "13:00"),
    SF=at("2027-10-04", "20:15"),
)
WEEKS = [LAST_WEEK, THIS_WEEK]
SETTINGS = {"waiver_day_of_week": 2.0, "waiver_clear_days": 2.0, "daily_waivers": 0.0}
TEAMS: dict[str, str | None] = {"p": "BUF", "thu": "KC", "bye": "DAL", "none": None}


def state(
    player: str = "p",
    *,
    settings: Mapping[str, float] = SETTINGS,
    moves: list[Any] | None = None,
    now: datetime = SUNDAY,
    weeks: list[WeekLines] | None = WEEKS,
    unread: bool = False,
) -> Add:
    transactions = None if unread else (moves or [])
    return sleeper_addable([player], TEAMS, settings, transactions, weeks, now)[player]


def move(
    when: datetime,
    *,
    adds: Mapping[str, object] | None = None,
    drops: Mapping[str, object] | None = None,
    kind: str = "free_agent",
    status: str = "complete",
) -> dict[str, Any]:
    return {
        "type": kind,
        "status": status,
        "status_updated": ms(when),
        "adds": adds,
        "drops": drops,
    }


def daily(digit: int, **more: float) -> dict[str, float]:
    """Daily waivers with ``digit`` on Sunday (and free agency the rest of the week)."""
    return SETTINGS | {"daily_waivers": 1.0, "daily_waivers_days": float(digit)} | more


def test_a_free_agent_can_be_added_until_his_game() -> None:
    assert state("p") is Add.NOW
    assert state("p", now=at("2027-10-03", "12:59")) is Add.NOW
    assert state("p", now=at("2027-10-03", "13:00")) is Add.CLAIM
    assert state("thu") is Add.CLAIM
    assert state("bye") is Add.NOW
    assert state("none") is Add.NOW


def test_last_weeks_players_are_on_waivers_until_the_run() -> None:
    # Tuesday, before Wednesday's run: the games of nine days ago have been run, last
    # Sunday's have not. The run is at midnight Pacific (3 AM Eastern).
    tuesday = at("2027-10-05", "12:00")
    assert state("p", now=tuesday) is Add.CLAIM
    assert state("p", now=at("2027-10-06", "02:59")) is Add.CLAIM
    assert state("p", now=at("2027-10-06", "03:00")) is Add.NOW
    # No game that week: on waivers from its last kickoff, like everyone else.
    assert state("bye", now=tuesday) is Add.CLAIM
    assert state("none", now=tuesday) is Add.CLAIM
    assert state("bye", now=at("2027-10-06", "03:00")) is Add.NOW
    assert state("p", now=at("2027-09-28", "12:00")) is Add.CLAIM


def test_the_last_run() -> None:
    wednesday = at("2027-09-29", "03:00")
    assert last_run(SUNDAY, 2, 0) == wednesday
    assert last_run(wednesday, 2, 0) == wednesday
    assert last_run(wednesday - timedelta(seconds=1), 2, 0) == at("2027-09-22", "03:00")
    assert last_run(SUNDAY, 2, 5) == at("2027-09-29", "08:00")


@pytest.mark.parametrize(
    ("clear", "ago", "expected"),
    [
        (0, 1, Add.NOW),
        (1, 23, Add.CLAIM),
        (1, 25, Add.NOW),
        (2, 47, Add.CLAIM),
        (2, 49, Add.NOW),
    ],
)
def test_a_dropped_player_waits_out_the_clear_days(clear: int, ago: int, expected: Add) -> None:
    dropped = move(SUNDAY - timedelta(hours=ago), drops={"p": 3})
    assert state(settings=SETTINGS | {"waiver_clear_days": clear}, moves=[dropped]) is expected


def test_dropped_soon_after_a_free_agent_add_is_free_again() -> None:
    drop_at = SUNDAY - timedelta(hours=2)
    added = move(drop_at - timedelta(hours=10), adds={"p": 3})
    dropped = move(drop_at, drops={"p": 3})
    assert state(moves=[dropped, added]) is Add.NOW
    # Added a day or more before, by claim, or by someone else: he goes on waivers.
    old = move(drop_at - timedelta(hours=25), adds={"p": 3})
    claimed = move(drop_at - timedelta(hours=10), adds={"p": 3}, kind="waiver")
    other = move(drop_at - timedelta(hours=10), adds={"p": 4})
    for before in (old, claimed, other):
        assert state(moves=[before, dropped]) is Add.CLAIM


def test_a_failed_or_odd_move_drops_nobody() -> None:
    recent = SUNDAY - timedelta(hours=2)
    odd = [
        move(recent, drops={"p": 3}, status="failed"),
        {"status": "complete", "drops": {"p": 3}},
        {"status": "complete", "status_updated": "now", "drops": {"p": 3}},
        "junk",
        move(recent),
    ]
    assert state(moves=odd) is Add.NOW


@pytest.mark.parametrize("roster", [[3], {"a": 1}, "3", None, 1.5, True])
def test_a_move_with_an_odd_roster_number_is_skipped(roster: object) -> None:
    recent = SUNDAY - timedelta(hours=2)
    odd = move(recent, drops={"p": roster})
    # He isn't counted as dropped (so he is free), and the real drop still counts.
    assert state(moves=[odd]) is Add.NOW
    assert state(moves=[odd, move(recent, drops={"p": 3})]) is Add.CLAIM


@pytest.mark.parametrize("roster", [[3], {"a": 1}, "3", None, 1.5, True])
@pytest.mark.parametrize("kind", ["free_agent", "waiver"])
def test_an_add_with_an_odd_roster_number_is_skipped(roster: object, kind: str) -> None:
    """The adds side too: it must not fail the page, nor hide a real add and drop."""
    recent = SUNDAY - timedelta(hours=2)
    odd = move(recent - timedelta(hours=1), adds={"p": roster}, kind=kind)
    assert state(moves=[odd]) is Add.NOW
    # A real add then a drop within a day still frees him, beside the odd one.
    real = move(recent - timedelta(hours=1), adds={"p": 3})
    assert state(moves=[odd, real, move(recent, drops={"p": 3})]) is Add.NOW


@pytest.mark.parametrize(
    ("digit", "expected"), [(0, Add.NOW), (1, Add.CLAIM), (2, Add.NO), (3, Add.NOW)]
)
def test_daily_waivers_by_sundays_digit(digit: int, expected: Add) -> None:
    assert state(settings=daily(digit)) is expected


def test_the_digits_run_monday_first() -> None:
    days = int("0123012", 4)
    assert [day_digit(days, d) for d in range(7)] == [0, 1, 2, 3, 0, 1, 2]


def test_a_daily_run_later_the_same_day() -> None:
    later = daily(3, daily_waivers_hour=10)  # 1 PM Eastern
    assert state(settings=later, now=at("2027-10-03", "12:00"), moves=[]) is Add.CLAIM
    assert state("bye", settings=later, now=at("2027-10-03", "13:00")) is Add.NOW


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"waiver_clear_days": 2.0},
        {"waiver_day_of_week": 2.0},
        SETTINGS | {"waiver_day_of_week": 9.0},
        SETTINGS | {"waiver_clear_days": 1.5},
        SETTINGS | {"daily_waivers": 1.0},
        SETTINGS | {"daily_waivers": 1.0, "daily_waivers_days": 0.0, "daily_waivers_hour": 24.0},
    ],
)
def test_missing_or_odd_settings_cant_tell(settings: dict[str, float]) -> None:
    assert state(settings=settings) is Add.UNKNOWN
    assert state("thu", settings=settings) is Add.CLAIM  # his game has been played


def test_unreadable_transactions_or_no_schedule() -> None:
    assert state(unread=True) is Add.UNKNOWN
    assert state("thu", unread=True) is Add.CLAIM
    assert state(weeks=None) is Add.UNKNOWN
    assert state(settings=daily(1), unread=True) is Add.CLAIM


def runs(
    player: str = "p",
    *,
    settings: Mapping[str, float] = SETTINGS,
    moves: list[Any] | None = None,
    now: datetime,
) -> datetime | None:
    found = sleeper_claim_runs({player: TEAMS[player]}, settings, moves or [], WEEKS, now)
    return found.get(player)


def test_a_claim_runs_at_the_leagues_next_weekly_run() -> None:
    wednesday = at("2027-10-06", "03:00")
    after_his_game = at("2027-10-03", "17:00")
    assert runs(now=after_his_game) == wednesday
    # Still held back when the week's run comes: when his own claim runs isn't known.
    late = [move(at("2027-10-05", "12:00"), drops={"p": 1})]
    assert runs(now=at("2027-10-05", "13:00"), moves=late) is None
    early = [move(at("2027-10-03", "16:30"), drops={"p": 1})]
    assert runs(now=after_his_game, moves=early) == wednesday


def test_no_claim_time_where_it_isnt_sure() -> None:
    now = at("2027-10-03", "17:00")
    assert runs(now=SUNDAY) is None  # his game hasn't put him on waivers
    assert runs(now=now, settings=daily(1)) is None
    assert runs(now=now, settings={}) is None
    teams = {"p": TEAMS["p"]}
    assert sleeper_claim_runs(teams, SETTINGS, None, WEEKS, now) == {}
    assert sleeper_claim_runs(teams, SETTINGS, [], None, now) == {}


def test_espns_claim_time_is_its_own_for_each_player() -> None:
    run = at("2027-10-06", "03:00")
    free = {
        "a": ("WAIVERS", ms(run)),
        "past": ("WAIVERS", ms(at("2027-10-02", "03:00"))),
        "free": ("FREEAGENT", ms(run)),
        "undated": ("WAIVERS", None),
    }
    assert espn_claim_runs(free, SUNDAY) == {"a": run}


def test_espn_by_its_own_status() -> None:
    read = at("2027-10-03", "08:00")
    run_before = ms(read - timedelta(hours=1))
    run_since = ms(read + timedelta(hours=1))
    run_later = ms(SUNDAY + timedelta(days=3))
    free = {
        "free": ("FREEAGENT", None, "BUF"),
        "waivers": ("WAIVERS", run_later, "BUF"),
        "ran": ("WAIVERS", run_since, "BUF"),
        "odd": ("WAIVERS", run_before, "BUF"),
        "undated": ("WAIVERS", None, "BUF"),
        "old": (None, None, "BUF"),
        "team": ("ONTEAM", None, "BUF"),
        "played": ("FREEAGENT", None, "KC"),
        "ran-played": ("WAIVERS", run_since, "KC"),  # run passed, but his game began
        "waiting-played": ("WAIVERS", run_later, "KC"),
    }
    games = lines(KC=at("2027-10-03", "09:30"), BUF=at("2027-10-03", "13:00"))
    assert espn_addable(free, read, SUNDAY, games) == {
        "free": Add.NOW,
        "waivers": Add.CLAIM,
        "ran": Add.NOW,
        "odd": Add.CLAIM,
        "undated": Add.CLAIM,
        "old": Add.UNKNOWN,
        "team": Add.UNKNOWN,
        "played": Add.UNKNOWN,
        "ran-played": Add.UNKNOWN,
        "waiting-played": Add.CLAIM,
    }
    assert espn_addable(free, read, SUNDAY, None)["played"] is Add.NOW
    assert espn_addable(free, read, SUNDAY, None)["ran-played"] is Add.NOW


def test_sunday_before_the_last_kickoff_puts_add_now_first() -> None:
    assert add_now_first(SUNDAY, THIS_WEEK)
    assert not add_now_first(at("2027-10-03", "13:00"), THIS_WEEK)  # nothing left today
    assert not add_now_first(at("2027-10-02", "12:00"), THIS_WEEK)  # Saturday
    assert not add_now_first(SUNDAY, None)
    assert add_now_first(
        at("2027-10-03", "23:30").astimezone(UTC), lines(A=at("2027-10-03", "23:45"))
    )


def test_look_again_from_wednesday_to_saturday() -> None:
    sunday = at("2027-10-03", "12:00")
    for day in ("2027-09-29", "2027-09-30", "2027-10-01", "2027-10-02"):
        assert look_again(at(day, "09:00")) == sunday
    for day in ("2027-09-27", "2027-09-28", "2027-10-03"):
        assert look_again(at(day, "09:00")) is None
    # The clocks go back that Sunday: still noon Eastern.
    assert look_again(at("2027-11-03", "09:00")) == at("2027-11-07", "12:00")


WEEK_1_2027 = lines(
    KC=at("2027-09-09", "20:20"),  # Thursday
    BUF=at("2027-09-12", "13:00"),
    DEN=at("2027-09-13", "20:15"),
)


def test_look_again_names_only_a_sunday_with_games() -> None:
    for day in ("2027-09-08", "2027-09-09", "2027-09-10", "2027-09-11"):
        assert look_again(at(day, "09:00"), WEEK_1_2027) == at("2027-09-12", "12:00")
    # The week before the opener: the coming Sunday (5 Sep) has no game.
    for day in ("2027-09-01", "2027-09-02", "2027-09-03", "2027-09-04"):
        assert look_again(at(day, "09:00"), WEEK_1_2027) is None
    # No readable schedule: the weekday decides, as before.
    assert look_again(at("2027-09-02", "09:00"), None) == at("2027-09-05", "12:00")


def test_look_again_reads_the_sunday_in_eastern_time_not_utc() -> None:
    # Monday 00:20 UTC is Sunday 8:20 PM Eastern: that Sunday has a game.
    late = lines(KC=datetime(2027, 9, 13, 0, 20, tzinfo=UTC))
    assert look_again(at("2027-09-10", "09:00"), late) == at("2027-09-12", "12:00")
    # Sunday 03:00 UTC is still Saturday night Eastern: no game that Sunday.
    early = lines(KC=datetime(2027, 9, 12, 3, 0, tzinfo=UTC))
    assert look_again(at("2027-09-10", "09:00"), early) is None


def _player(pid: str, points: float, position: str = "RB") -> LivePlayer:
    return LivePlayer(pid, pid, Position(position), "BUF", None, points, points)


PLAYERS = {
    p.player_id: p
    for p in (_player("mine", 5), _player("bench", 4), _player("claim", 20), _player("now", 15))
}


def _advise(addable: Mapping[str, Add] | None, first: bool) -> LiveAdvice:
    return advise(
        week=4,
        roster_positions=[RosterSlot.RB.value, "BN"],
        roster=["mine", "bench"],
        rostered=frozenset({"mine", "bench"}),
        players=PLAYERS,
        budget_left=100,
        projections_at=None,
        addable=addable,
        add_now_first=first,
    )


def test_on_sunday_what_can_be_added_now_is_listed_first() -> None:
    plain = _advise(None, False)
    assert [m.add.player_id for m in plain.moves] == ["claim"]
    states = {"claim": Add.CLAIM, "now": Add.NOW}
    assert [m.add.player_id for m in _advise(states, False).moves] == ["claim"]
    sunday = _advise(states, True)
    assert [m.add.player_id for m in sunday.moves] == ["now", "claim"]
    # The claim is valued on the roster the first move leaves.
    assert sunday.moves[1].gain < plain.moves[0].gain
    assert sunday.moves[1].drop is not None
    assert sunday.moves[1].drop.player_id != sunday.moves[0].drop.player_id  # type: ignore[union-attr]


def test_nobody_waiting_leaves_the_moves_as_they_were() -> None:
    states = {"claim": Add.NOW, "now": Add.UNKNOWN}
    assert _advise(states, True).moves == _advise(None, False).moves


def test_the_sleeper_page_says_how_each_move_is_made(
    league: FakeSleeperAPI,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Read the transactions again each time: the test changes them between pages.
    monkeypatch.setattr("ontheclock.waivers.service.TRANSACTIONS_TTL_SECONDS", 0.0)
    info = league.responses[f"/league/{LEAGUE}"]
    info["settings"] |= {"waiver_day_of_week": 2, "waiver_clear_days": 2}
    league.responses[f"/league/{LEAGUE}/transactions/14"] = []
    league.responses[f"/league/{LEAGUE}/transactions/15"] = []
    sunday = at("2026-12-20", "11:00")  # the clock the stand-in below reads
    games = lines(KC=at("2026-12-20", "13:00"))

    class Lines:
        def now(self) -> datetime:
            return sunday

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return games if week == 15 else lines(KC=at("2026-12-13", "13:00"))

    def get(api: TestClient) -> Any:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        return api.get(ROUTE, params={"user": "me_user"}).json()

    with _api() as api:
        body = get(api)
        [first, *_] = body["moves"]
        assert (first["add"]["playerId"], first["addable"], first["bid"]) == ("fa", "now", None)
        assert body["lookAgain"] is None
        sunday = at("2026-12-19", "11:00")  # Saturday: a claim is listed as it was
        league.responses[f"/league/{LEAGUE}/transactions/15"] = [
            move(sunday - timedelta(hours=1), drops={"fa": 2})
        ]
        [first, *_] = get(api)["moves"]
        assert (first["addable"], first["bid"] is not None) == ("claim", True)
        assert "claimRuns" not in first  # his team's game didn't put him there
        league.broken[f"/league/{LEAGUE}/transactions/15"] = 500
        [first, *_] = get(api)["moves"]
        assert first["addable"] == "unknown"


def test_the_sleeper_page_says_when_a_claim_runs(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    settings = league.responses[f"/league/{LEAGUE}"]["settings"]
    settings |= {"waiver_day_of_week": 2, "waiver_clear_days": 2}
    for week in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []

    class Lines:
        def now(self) -> datetime:
            return at("2026-12-15", "10:00")  # Tuesday: last week's players are still on waivers

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return lines(KC=at("2026-12-20" if week == 15 else "2026-12-13", "13:00"))

    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        moves = api.get(ROUTE, params={"user": "me_user"}).json()["moves"]
        claimed = [m for m in moves if m["addable"] == "claim"]
        assert claimed
        for move_ in claimed:
            assert datetime.fromisoformat(move_["claimRuns"]) == at("2026-12-16", "03:00")
        league.broken[f"/league/{LEAGUE}/transactions/15"] = 500
        api.app.state.waivers._moves_kept.clear()  # type: ignore[attr-defined]
        moves = api.get(ROUTE, params={"user": "me_user"}).json()["moves"]
        assert all("claimRuns" not in m for m in moves)


def test_a_claims_time_and_the_shown_numbers_ask_sleeper_nothing_more(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    """With a claim in the list and ESPN's week held, the league is not read again."""
    settings = league.responses[f"/league/{LEAGUE}"]["settings"]
    settings |= {"waiver_day_of_week": 2, "waiver_clear_days": 2}
    for week in (14, 15):
        league.responses[f"/league/{LEAGUE}/transactions/{week}"] = []

    class Lines:
        def now(self) -> datetime:
            return at("2026-12-15", "10:00")

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return lines(KC=at("2026-12-20" if week == 15 else "2026-12-13", "13:00"))

    class Held:
        def held(self, *args: Any) -> bool:
            return True

        async def apply(self, players: Any, *args: Any, **more: Any) -> Any:
            return players

        async def warm(self, *args: Any, **more: Any) -> None:
            return None

    def reads(api: TestClient) -> int:
        before = len(league.router.calls)
        moves = api.get(ROUTE, params={"user": "me_user"}).json()["moves"]
        assert any("claimRuns" in m for m in moves)
        made = list(league.router.calls)[before:]
        return sum(c.request.url.path.endswith(f"/league/{LEAGUE}") for c in made)

    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        reads(api)  # what is kept after a first visit is kept
        without = reads(api)
        api.app.state.waivers._average = Held()  # type: ignore[attr-defined]
        assert reads(api) == without == 2  # the advice and "pickups off", as before


def test_the_espn_page_says_when_a_claim_runs() -> None:
    def player(pid: int, points: float, **more: Any) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 2,
                "projected": points, "seasonProjected": points * 10, **more}  # fmt: skip

    run = at("2026-12-16", "03:00")

    class Lines:
        def now(self) -> datetime:
            return at("2026-12-15", "10:00")

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return lines(BUF=at("2026-12-20", "13:00"))

    body = {
        "season": 2026,
        "period": 15,
        "teamId": 1,
        "lineupSlotCounts": {"2": 1, "20": 1},
        "regularWeeks": 14,
        "finalScoringPeriod": 17,
        "teams": [{"id": 1, "players": [1, 2]}],
        "players": [
            player(1, 5),
            player(2, 4),
            player(3, 20, status="WAIVERS", waiverProcessDate=ms(run)),
        ],
    }
    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        route = "/api/v1/espn/leagues/42/waivers"
        for answer in (api.post(route, json=body), api.get(route)):
            [move_] = answer.json()["moves"]
            assert datetime.fromisoformat(move_["claimRuns"]) == run


def test_a_left_over_hour_counts_only_with_daily_waivers() -> None:
    left_over = SETTINGS | {"daily_waivers_hour": 21.0}
    assert state("p", settings=left_over, now=at("2027-09-29", "09:00")) is Add.NOW


def test_the_daily_digit_turns_at_midnight_pacific() -> None:
    # Sunday's digit 1 (claims all day), Saturday's 0.
    assert state("bye", settings=daily(1), now=at("2027-10-03", "02:59")) is Add.NOW
    assert state("bye", settings=daily(1), now=at("2027-10-03", "03:00")) is Add.CLAIM


def test_a_league_with_adds_off() -> None:
    assert state(settings=SETTINGS | {"disable_adds": 1.0}) is Add.NO
    assert state(settings=SETTINGS | {"disable_adds": 0.0}) is Add.NOW
    assert state(settings={"disable_adds": 1.0}, weeks=None) is Add.NO


@pytest.mark.parametrize(("hours", "expected"), [(23, Add.NOW), (24, Add.NOW), (25, Add.CLAIM)])
def test_the_day_after_a_free_agent_add(hours: int, expected: Add) -> None:
    drop_at = SUNDAY - timedelta(hours=2)
    moves = [move(drop_at - timedelta(hours=hours), adds={"p": 3}), move(drop_at, drops={"p": 3})]
    assert state(moves=moves) is expected


@pytest.mark.parametrize("kind", ["trade", "waiver"])
def test_an_add_followed_by_a_trade_or_claim_is_forgotten(kind: str) -> None:
    drop_at = SUNDAY - timedelta(hours=2)
    moves = [
        move(drop_at - timedelta(hours=5), adds={"p": 3}),
        move(drop_at - timedelta(hours=4), adds={"p": 3}, kind=kind),
        move(drop_at, drops={"p": 3}),
    ]
    assert state(moves=moves) is Add.CLAIM


def test_without_settings_an_old_kickoff_says_nothing() -> None:
    old = lines(KC=SUNDAY - timedelta(days=5), BUF=SUNDAY + timedelta(hours=2))
    assert state("thu", settings={}, weeks=[old]) is Add.UNKNOWN
    assert state("thu", settings={}) is Add.CLAIM


def test_on_sunday_a_claim_is_worth_nothing_this_week() -> None:
    states = {"claim": Add.CLAIM, "now": Add.NOW}
    saturday, sunday = _advise(states, False), _advise(states, True)
    [before] = saturday.moves
    after = next(m for m in sunday.moves if m.add.player_id == "claim")
    assert not before.from_next_week
    assert after.from_next_week
    locked = _advise({"claim": Add.NO, "now": Add.NOW}, True)
    assert next(m for m in locked.moves if m.add.player_id == "claim").from_next_week


@pytest.mark.parametrize(("helper", "shown"), [(None, 5), (SMALL_MOVES_HELPER, 4)])
def test_no_more_moves_than_are_shown_across_both_passes(helper: Helper | None, shown: int) -> None:
    rows = [_player("mine", 1, "QB"), _player("wr", 1, "WR"), _player("te", 1, "TE")]
    rows += [_player("k", 1, "K"), _player("def", 1, "DEF"), _player("rb", 1)]
    best = {"mine": "QB", "wr": "WR", "te": "TE", "k": "K", "def": "DEF", "rb": "RB"}
    free = [_player(f"new-{k}", 30, v) for k, v in best.items()]
    advice = advise(
        week=4,
        roster_positions=["QB", "WR", "TE", "K", "DEF", "RB"],
        roster=[p.player_id for p in rows],
        rostered=frozenset(p.player_id for p in rows),
        players={p.player_id: p for p in (*rows, *free)},
        budget_left=100,
        projections_at=None,
        addable={"new-rb": Add.CLAIM},
        add_now_first=True,
        helper=helper,
    )
    ids = [m.add.player_id for m in advice.moves]
    assert len(ids) == len(set(ids)) == shown
    assert "new-rb" not in ids


def test_a_claim_after_an_ir_move_uses_the_roster_it_leaves() -> None:
    hurt = LivePlayer("hurt", "hurt", Position.RB, "BUF", "Out", 0.0, 8.0)
    players = PLAYERS | {"hurt": hurt, "two": _player("two", 14, "WR")}
    advice = advise(
        week=4,
        roster_positions=["RB", "WR", "BN"],
        roster=["mine", "bench", "hurt"],
        rostered=frozenset({"mine", "bench", "hurt"}),
        players=players,
        budget_left=100,
        projections_at=None,
        stash=["hurt"],
        open_ir=1,
        addable={"claim": Add.CLAIM},
        add_now_first=True,
    )
    moved = [m for m in advice.moves if m.to_ir is not None]
    assert len(moved) == 1  # the one IR slot is used once
    added = [m.add.player_id for m in advice.moves]
    assert len(added) == len(set(added))
    assert added[-1] == "claim"


def test_an_espn_league_on_sunday_lists_the_free_one_first() -> None:
    from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice

    def player(pid: int, points: float, **more: Any) -> dict[str, Any]:
        return {"id": pid, "fullName": f"P{pid}", "defaultPositionId": 2, "proTeamId": 2,
                "projected": points, "seasonProjected": points * 10, **more}  # fmt: skip

    later = ms(at("2027-10-06", "03:00"))
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 1, "20": 1},
            "teams": [{"id": 1, "players": [1, 2]}],
            "players": [
                player(1, 5),
                player(2, 4),
                player(3, 20, status="WAIVERS", waiverProcessDate=later),
                player(4, 15, status="FREEAGENT"),
            ],
        }
    )
    games = lines(BUF=at("2027-10-03", "13:00"))
    sunday = espn_advice(snapshot, at("2027-10-03", "08:00"), games, SUNDAY)
    assert [m.add.player_id for m in sunday.moves][:1] == ["4"]
    assert sunday.addable == {"3": Add.CLAIM, "4": Add.NOW}
    saturday = espn_advice(snapshot, at("2027-10-02", "08:00"), games, at("2027-10-02", "09:00"))
    assert [m.add.player_id for m in saturday.moves][:1] == ["3"]


def test_trending_players_and_swaps_say_it_too() -> None:
    import asyncio

    from ontheclock.api.waivers import streamed
    from ontheclock.waivers.live import Trending

    mine = LivePlayer("KC", "KC", Position.DEF, "KC", None, 5.0, 5.0)
    other = LivePlayer("SF", "SF", Position.DEF, "SF", None, 8.0, 8.0)
    held = LivePlayer("BUF", "BUF", Position.DEF, "BUF", None, 9.0, 9.0)
    games = WeekLines(
        {
            "KC": Game(-1, 44, True, at("2027-10-03", "13:00")),
            "SF": Game(8, 44, True, at("2027-10-03", "13:00")),
            "BUF": Game(12, 44, True, at("2027-10-03", "13:00")),
        },
        SUNDAY,
    )

    class Lines:
        def now(self) -> datetime:
            return SUNDAY

        async def week(self, season: int, week: int) -> WeekLines:
            return games

    advice = advise(
        week=4,
        roster_positions=["DEF", "BN"],
        roster=["KC"],
        rostered=frozenset({"KC"}),
        players={p.player_id: p for p in (mine, other, held)},
        budget_left=100,
        projections_at=None,
        season=2027,
        trending=Trending({"SF": 3, "BUF": 9}, SUNDAY),
        addable={"SF": Add.NOW, "BUF": Add.CLAIM},
        add_now_first=True,
    )
    out = asyncio.run(streamed(advice, Lines()))  # type: ignore[arg-type]
    [swap] = out.streams
    assert (swap.add.player_id, swap.addable, swap.bid) == ("SF", "now", None)
    assert {t.player.player_id: t.addable for t in out.trending} == {"BUF": "claim", "SF": "now"}


def test_a_chopped_teams_listed_player_cant_be_told(league: FakeSleeperAPI) -> None:  # noqa: F811
    info = league.responses[f"/league/{LEAGUE}"]
    info["settings"] |= {"type": 3, "waiver_day_of_week": 2, "waiver_clear_days": 2}
    league.responses[f"/league/{LEAGUE}/transactions/14"] = []
    league.responses[f"/league/{LEAGUE}/transactions/15"] = []
    games = lines(KC=at("2026-12-20", "13:00"))

    class Lines:
        def now(self) -> datetime:
            return at("2026-12-20", "11:00")

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return games if week == 15 else lines(KC=at("2026-12-13", "13:00"))

    league.responses[f"/league/{LEAGUE}/rosters"].append(
        {"roster_id": 9, "owner_id": "9", "players": ["fa"], "settings": {"eliminated": 1}}
    )
    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    [move_] = [m for m in body["moves"] if m["add"]["playerId"] == "fa"]
    assert move_["addable"] == "unknown"


def test_a_week_of_transactions_is_kept_a_minute_and_only_so_many() -> None:
    import asyncio

    from ontheclock.waivers.service import TRANSACTIONS_KEPT, WaiverService

    clock = [0.0]
    asked: list[str] = []
    answer: list[object] = [[{"n": 1}]]

    class Client:
        async def get_raw(self, path: str) -> object:
            asked.append(path)
            return answer[0]

    service = WaiverService(Client(), monotonic=lambda: clock[0])  # type: ignore[arg-type]

    def read(name: str) -> list[object] | None:
        return asyncio.run(service._transactions(name, 3))

    assert read("a") == [{"n": 1}]
    answer[0] = [{"n": 2}]
    clock[0] = 59.0
    assert read("a") == [{"n": 1}]
    clock[0] = 60.0
    assert read("a") == [{"n": 2}]
    assert len(asked) == 2
    answer[0] = "junk"
    assert read("junk") is None
    assert read("junk") is None  # an unreadable answer is not kept
    assert len(asked) == 4
    answer[0] = []
    for n in range(TRANSACTIONS_KEPT - 1):
        read(f"league-{n}")
    before = len(asked)
    assert read("a") == [{"n": 2}]  # 32 are held
    assert len(asked) == before
    read("one-more")
    assert read("a") == []  # the oldest made room
    assert len(asked) == before + 2


def _page(
    fake: FakeSleeperAPI, now: datetime, weeks: dict[int, WeekLines | None]
) -> dict[str, Any]:
    class Lines:
        def now(self) -> datetime:
            return now

        async def byes(self, season: int) -> None:
            return None

        async def week(self, season: int, week: int) -> WeekLines | None:
            return weeks.get(week)

    fake.responses[f"/league/{LEAGUE}"]["settings"] |= {
        "waiver_day_of_week": 2,
        "waiver_clear_days": 2,
    }
    with _api() as api:
        api.app.state.game_lines = Lines()  # type: ignore[attr-defined]
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_on_sunday_the_sleeper_page_puts_the_free_one_first(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    rows = [*PROJECTED, _row("free", "RB", 13)]
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=rows)
        )
    sunday = at("2026-12-20", "11:00")
    # Dropped an hour ago, filed under last week: better than "free", but on waivers.
    league.responses[f"/league/{LEAGUE}/transactions/14"] = [
        move(sunday - timedelta(hours=1), drops={"fa": 2})
    ]
    league.responses[f"/league/{LEAGUE}/transactions/15"] = []
    weeks: dict[int, WeekLines | None] = {
        14: lines(KC=at("2026-12-13", "13:00")),
        15: lines(KC=at("2026-12-20", "13:00")),
    }
    body = _page(league, sunday, weeks)
    first = body["moves"][0]
    assert (first["add"]["playerId"], first["addable"]) == ("free", "now")
    # Without last week's schedule nobody can be told.
    body = _page(league, sunday, weeks | {14: None})
    assert {m["addable"] for m in body["moves"]} == {"unknown"}


def test_before_sunday_a_defense_on_waivers_is_still_offered(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    _with_defenses(league, ["KC"])
    saturday = at("2026-12-19", "11:00")
    league.responses[f"/league/{LEAGUE}/transactions/14"] = []
    league.responses[f"/league/{LEAGUE}/transactions/15"] = [
        move(saturday - timedelta(hours=1), drops={"BUF": 2})
    ]
    this = WeekLines(
        {
            "KC": Game(-10, 44, True, at("2026-12-20", "13:00")),
            "BUF": Game(10, 44, True, at("2026-12-20", "13:00")),
        },
        saturday,
    )
    weeks: dict[int, WeekLines | None] = {14: lines(KC=at("2026-12-13", "13:00")), 15: this}
    [swap] = _page(league, saturday, weeks)["streams"]
    assert (swap["add"]["playerId"], swap["addable"]) == ("BUF", "claim")


def test_add_now_first_waits_for_sunday_and_monday_even_with_a_game_today() -> None:
    # Thursday night and Saturday games don't put it first: a claim still runs in time
    # to count for the games on Sunday.
    assert not add_now_first(at("2027-09-30", "12:00"), THIS_WEEK)  # KC at 8:15 PM
    assert not add_now_first(at("2027-10-02", "12:00"), lines(A=at("2027-10-02", "20:00")))
    assert add_now_first(at("2027-10-04", "12:00"), THIS_WEEK)  # Monday night, SF


def test_a_daily_run_later_today_has_not_run_yet() -> None:
    # Wednesday 11 AM Pacific, a run at noon Pacific: last Sunday's player is still
    # on waivers, the run that frees him is the one at noon.
    wednesday = at("2027-10-06", "14:00")
    settings = daily(0, daily_waivers_hour=12.0)
    assert state("p", settings=settings, now=wednesday) is Add.CLAIM
    assert state("p", settings=settings, now=at("2027-10-06", "15:00")) is Add.NOW


def test_an_earlier_drop_is_forgotten_after_a_quick_add_and_drop() -> None:
    # Dropped to waivers five days ago (a week of clearing), then added as a free agent
    # and dropped again within a day: free again, not still waiting out the first drop.
    settings = SETTINGS | {"waiver_clear_days": 7.0}
    first = move(SUNDAY - timedelta(days=5), drops={"p": 3})
    added = move(SUNDAY - timedelta(days=3), adds={"p": 3})
    again = move(SUNDAY - timedelta(days=3) + timedelta(hours=2), drops={"p": 3})
    assert state(settings=settings, moves=[first]) is Add.CLAIM
    assert state(settings=settings, moves=[first, added, again]) is Add.NOW


HOURS = [at("2027-09-28", "00:30") + timedelta(hours=3 * n) for n in range(56)]


@pytest.mark.parametrize("clear", [1.0, 2.0, 3.0])
@pytest.mark.parametrize("daily", [0.0, 1.0])
def test_leaving_last_weeks_moves_unread_never_changes_an_answer(
    clear: float, daily: float
) -> None:
    """Every hour of a week, against every moment a player can have been added last week and
    dropped last week or this one: where the read is skipped, the answer is the same."""
    settings = {**SETTINGS, "waiver_clear_days": clear, "daily_waivers": daily}
    settings["daily_waivers_days"] = 5461.0  # a run on every day of the week
    first = THIS_WEEK.games["KC"].kickoff
    skipped = 0
    for now in HOURS:
        for hours in range(-120, 80, 5):
            dropped = first + timedelta(hours=hours)
            if dropped > now:
                continue
            for held in (2, 20, 30, 200):
                added = dropped - timedelta(hours=held)
                adds, drops = move(added, adds={"p": 1}), move(dropped, drops={"p": 1})
                # The latest a move can still be filed under the week before.
                for turned in (first - timedelta(days=2), first + WEEK_TURNED):
                    last = [m for m, t in ((adds, added), (drops, dropped)) if t < turned]
                    this = [m for m, t in ((adds, added), (drops, dropped)) if t >= turned]
                    if last_week_moves_matter(settings, THIS_WEEK, now) or last_week_adds_matter(
                        settings, THIS_WEEK, this, now
                    ):
                        continue
                    skipped += bool(last)
                    assert state(settings=settings, moves=this, now=now) == state(
                        settings=settings, moves=[*last, *this], now=now
                    ), (now, added, dropped, turned)
    assert skipped > 100


def test_last_weeks_moves_are_read_while_they_can_matter_and_not_on_sunday() -> None:
    assert last_week_moves_matter(SETTINGS, THIS_WEEK, at("2027-09-29", "12:00"))
    assert not last_week_moves_matter(SETTINGS, THIS_WEEK, SUNDAY)
    assert last_week_moves_matter(SETTINGS, None, SUNDAY)  # no schedule: read them
    assert moves_matter(SETTINGS, WEEKS)
    assert not moves_matter({**SETTINGS, "disable_adds": 1.0}, WEEKS)
    assert not moves_matter(SETTINGS, None)
