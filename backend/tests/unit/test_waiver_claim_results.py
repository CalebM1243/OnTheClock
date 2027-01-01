"""What became of a person's own claims in the last waiver run (issue #1715)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from ontheclock.waivers.claims import NEWS_FOR, ClaimResult, RunResults, last_results
from ontheclock.waivers.matchup import Game, WeekLines
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import LEAGUE, ROUTE, _api, league  # noqa: F401

RUN = datetime(2026, 12, 16, 8, 0, 1, tzinfo=UTC)  # a Wednesday, 3 AM Eastern
MORNING = RUN + timedelta(hours=5)
THURSDAY = datetime(2026, 12, 18, 1, 15, tzinfo=UTC)
# Sleeper's own words, as read in 60 real leagues of 2025.
TAKEN = "This player was claimed by another owner."
FULL = "Unfortunately, your roster will have too many players after this transaction."
DONE = "Your waiver claim was processed successfully!"


def move(
    player: str,
    roster: int = 1,
    *,
    won: bool = False,
    bid: int | None = 5,
    drop: str | None = None,
    note: str | None = None,
    at: datetime = RUN,
    seq: int = 0,
) -> dict[str, Any]:
    settings = {"seq": seq} | ({} if bid is None else {"waiver_bid": bid})
    return {
        "type": "waiver",
        "status": "complete" if won else "failed",
        "status_updated": int(at.timestamp() * 1000),
        "roster_ids": [roster],
        "adds": {player: roster},
        "drops": None if drop is None else {drop: roster},
        "settings": settings,
        "metadata": {"notes": note or (DONE if won else TAKEN)},
    }


def results(*moves: object, now: datetime = MORNING) -> tuple[ClaimResult, ...]:
    found = last_results(moves, 1, [], now)
    return () if found is None else found.claims


def test_won_and_lost_to_a_higher_bid() -> None:
    moves = [
        move("def", bid=5, seq=0),
        move("def", 7, won=True, bid=14),
        move("wr", won=True, bid=11, drop="te", seq=1),
        move("rb", 3, won=True, bid=2),
    ]
    assert results(*moves) == (
        ClaimResult("wr", True, 11, "te"),
        ClaimResult("def", False, 5, None, 7, 14),
    )


@pytest.mark.parametrize(
    "moves",
    [
        [move("wr"), move("rb", 7, won=True)],
        [move("wr", note=FULL), move("wr", 7, won=True, bid=1)],
        [move("wr"), move("wr", 7, won=True, at=RUN + timedelta(hours=3))],
        [move("wr"), {**move("wr", 7, won=True), "type": "free_agent"}],
        [move("wr", 7, won=True)],
        [{**move("wr"), "type": "trade"}, None, "odd", {**move("wr"), "adds": None}],
        [{**move("wr", won=True), "roster_ids": ["1"]}, {**move("wr"), "status_updated": "x"}],
        [],
    ],
    ids=[
        "no other team got him",
        "no room for him, whoever got him",
        "taken in a later run",
        "picked up after the run",
        "somebody else's claim",
        "not claims",
        "odd numbers",
        "nothing",
    ],
)
def test_nothing_certain_is_not_said(moves: list[object]) -> None:
    assert results(*moves) == ()


def test_the_claims_after_a_won_one_for_the_same_spot_are_left_out() -> None:
    chain = [
        move("wr", won=True, drop="te", seq=0),
        move("rb", drop="te", note=FULL, seq=1),
        move("wr2", drop="te", note=FULL, seq=2),
    ]
    assert results(*chain) == (ClaimResult("wr", True, 5, "te"),)


def test_one_loss_for_a_player_claimed_twice() -> None:
    twice = [
        move("wr", drop="te", bid=9, seq=0),
        move("wr", drop="qb", bid=4, seq=1),
        move("wr", 2, won=True, bid=10),
    ]
    assert results(*twice) == (ClaimResult("wr", False, 9, None, 2, 10),)
    # Claimed twice and won: the second one failed because of the first.
    assert results(move("wr", won=True, drop="te"), move("wr", drop="qb", seq=1)) == (
        ClaimResult("wr", True, 5, "te"),
    )


def test_a_league_without_bids_and_an_answer_without_the_reason() -> None:
    lost = {**move("wr", bid=None), "metadata": None}
    assert results(lost, move("wr", 4, won=True, bid=None)) == (
        ClaimResult("wr", False, None, None, 4, None),
    )


def test_a_player_the_team_has_got_since_is_not_called_lost() -> None:
    moves = [move("wr"), move("wr", 7, won=True)]
    assert last_results(moves, 1, ["wr"], MORNING) is None


def test_only_the_last_run_and_for_a_day_and_a_half() -> None:
    before = move("rb", won=True, at=RUN - timedelta(days=1))
    assert results(before, move("wr", won=True)) == (ClaimResult("wr", True, 5),)
    # Its later run without a claim of his doesn't hide his own.
    assert results(before, move("wr", 2, won=True)) == (ClaimResult("rb", True, 5),)
    late = RUN + NEWS_FOR
    assert results(move("wr", won=True), now=late - timedelta(minutes=1)) != ()
    assert results(move("wr", won=True), now=late) == ()
    assert results(move("wr", won=True), now=RUN - timedelta(minutes=1)) == ()


def test_it_ends_at_the_next_kickoff() -> None:
    found = RunResults(RUN, ())
    sunday = datetime(2026, 12, 20, 18, tzinfo=UTC)
    assert found.until([sunday, RUN + timedelta(hours=20)]) == RUN + timedelta(hours=20)
    assert found.until([sunday, RUN - timedelta(hours=20)]) == RUN + NEWS_FOR
    assert found.until([]) == RUN + NEWS_FOR


# ------------------------------------------------------------------- the answer


class Lines:
    """The schedule (one Thursday game, then Sunday's) and the clock."""

    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    async def week(self, season: int, week: int) -> WeekLines:
        ago = timedelta(weeks=15 - week)
        thursday, sunday = THURSDAY - ago, THURSDAY + timedelta(days=2, hours=17) - ago
        games = {"SF": Game(-3, 44, True, thursday), "KC": Game(-3, 44, True, sunday)}
        return WeekLines(games, self._now)

    async def byes(self, season: int) -> None:
        return None


def _mine(
    fake: FakeSleeperAPI, *moves: dict[str, Any], now: datetime = MORNING, **settings: int
) -> tuple[dict[str, Any], list[str]]:
    """The answer, and the paths Sleeper was asked for. The run is filed under week 14."""
    info = fake.responses[f"/league/{LEAGUE}"]
    info["settings"] = {
        "waiver_type": 2, "waiver_budget": 100, "waiver_day_of_week": 2, "waiver_clear_days": 1,
        **settings,
    }  # fmt: skip
    fake.responses[f"/league/{LEAGUE}/transactions/14"] = list(moves)
    fake.responses[f"/league/{LEAGUE}/transactions/15"] = []
    fake.responses[f"/league/{LEAGUE}/users"] = [
        {"user_id": "2", "display_name": "someone_else", "metadata": {"team_name": "The Others"}}
    ]
    fake.calls.clear()
    with _api() as api:
        api.app.state.game_lines = Lines(now)  # type: ignore[attr-defined]
        response = api.get(ROUTE, params={"user": "me_user"})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body, list(fake.calls)


def test_the_answer_says_who_got_whom(league: FakeSleeperAPI) -> None:  # noqa: F811
    won = move("r1", won=True, bid=11, drop="gone", seq=1)
    body, _ = _mine(league, won, move("theirs"), move("theirs", 2, won=True, bid=14))
    claims = body["claims"]
    assert claims["ranAt"] == "2026-12-16T08:00:01Z"
    assert claims["until"] == "2026-12-17T20:00:01Z"
    first, second = claims["claims"]
    assert (first["player"]["name"], first["won"], first["bid"]) == ("P r1", True, 11)
    assert first["dropped"]["playerId"] == "gone"
    assert (first["winner"], first["winnerBid"]) == (None, None)
    assert (second["player"]["name"], second["won"], second["bid"]) == ("P theirs", False, 5)
    # The name the team was given, never the person's username.
    assert (second["winner"], second["winnerBid"]) == ("The Others", 14)
    assert "someone_else" not in str(claims)


def test_a_team_without_a_name_goes_by_its_number(league: FakeSleeperAPI) -> None:  # noqa: F811
    body, _ = _mine(league, move("theirs"), move("theirs", 7, won=True, bid=14))
    assert body["claims"]["claims"][0]["winner"] == "Team 7"


@pytest.mark.parametrize(
    ("moves", "now"),
    [
        ([], MORNING),
        ([move("theirs")], MORNING),
        ([move("r1", won=True)], RUN + NEWS_FOR),
        ([move("r1", won=True, at=THURSDAY - timedelta(hours=9))], THURSDAY),
    ],
    ids=["no claims", "nothing certain", "36 hours later", "the week's first kickoff"],
)
def test_no_field_without_news(
    league: FakeSleeperAPI,  # noqa: F811
    moves: list[dict[str, Any]],
    now: datetime,
) -> None:
    body, _ = _mine(league, *moves, now=now)
    assert "claims" not in body


def test_an_unreadable_answer_says_nothing(league: FakeSleeperAPI) -> None:  # noqa: F811
    league.broken[f"/league/{LEAGUE}/transactions/14"] = 503
    body, _ = _mine(league, move("r1", won=True))
    assert "claims" not in body


def test_sleeper_is_asked_for_nothing_more(league: FakeSleeperAPI) -> None:  # noqa: F811
    _, before = _mine(league)
    body, won = _mine(league, move("r1", won=True))
    assert "claims" in body
    assert sorted(won) == sorted(before)
    # Who won a lost player is a team's name: the members, which the client keeps a day
    # and the Lineup tab reads on the same page.
    body, lost = _mine(league, move("theirs"), move("theirs", 2, won=True))
    assert "claims" in body
    assert sorted(lost) == sorted([*before, f"/league/{LEAGUE}/users"])
