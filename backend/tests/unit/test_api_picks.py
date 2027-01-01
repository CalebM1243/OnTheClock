"""Pick the winners (#2232): made-up weeks, a clock the test sets, two accounts."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.lineups.nfl_games import NflGame
from ontheclock.main import create_app
from ontheclock.picks import NO_PICKS, Decided, PickLimitError, PickStore, WeekPicks, tally
from ontheclock.sealing import DataKey
from ontheclock.waivers.matchup import ScheduledGame, parse_games
from tests.conftest import FakeSleeperAPI

SUNDAY = datetime(2027, 9, 12, 17, 0, tzinfo=UTC)


def _game(
    week: int,
    away: str,
    home: str,
    *,
    at: datetime = SUNDAY,
    spread: float | None = 3.0,
    result: float | None = None,
) -> ScheduledGame:
    return ScheduledGame(week, away, home, at, spread, result)


class Lines:
    """The schedule file and the server's clock."""

    def __init__(self) -> None:
        self.at = SUNDAY - timedelta(days=2)
        self.games = [
            _game(1, "KC", "BUF", at=SUNDAY - timedelta(days=3), result=-7),
            _game(1, "DAL", "NYG", result=None),
            _game(1, "SF", "SEA", spread=-2.5),
            _game(2, "KC", "DEN", at=SUNDAY + timedelta(days=7)),
            _game(19, "BUF", "KC", at=SUNDAY + timedelta(days=130)),
        ]

    def now(self) -> datetime:
        return self.at

    async def season_games(self, season: int) -> list[ScheduledGame]:
        return self.games if season == 2027 else []

    async def pairs(self, season: int, week: int) -> list[tuple[str, str, datetime]]:
        return []


class Clock:
    def __init__(self) -> None:
        self.live: dict[int, list[NflGame]] = {}

    async def games(self, season: int, week: int) -> tuple[datetime, list[NflGame]] | None:
        found = self.live.get(week)
        return (SUNDAY, found) if found else None


@pytest.fixture
def server(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> Iterator[tuple[TestClient, Lines, Clock, dict[str, dict[str, str]]]]:
    fake_sleeper.responses["/state/nfl"] = {"season": "2027", "week": 1, "season_type": "regular"}
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        keys = {name: store.create(name)[1] for name in ("ann", "bo")}
    auth = {name: {"Authorization": f"Bearer {key}"} for name, key in keys.items()}
    settings = Settings(
        environment="production",
        accounts_db=accounts,
        admin_token="a" * 40,  # type: ignore[arg-type]
        api_requests_per_minute=100_000,
    )
    with TestClient(create_app(settings)) as api:
        lines, clock = Lines(), Clock()
        api.app.state.game_lines = lines  # type: ignore[attr-defined]
        api.app.state.game_clock = clock  # type: ignore[attr-defined]
        yield api, lines, clock, auth


URL = "/api/v1/picks/2027/1"


def _pick(game: str, side: str | None) -> dict[str, Any]:
    return {"picks": [{"game": game, "side": side}]}


def _games(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {g["id"]: g for g in body["games"]}


@pytest.mark.parametrize(
    ("state", "days", "shown"),
    [
        # The next round isn't set yet: the last one played.
        ({"season": "2027", "season_type": "post", "week": 2}, 131, (2027, 19)),
        # The new season has no schedule: the one before, to its end.
        ({"season": "2028", "season_type": "off", "week": 0}, 170, (2027, 19)),
        ({"season": "2028", "season_type": "pre", "week": 1}, 320, (2027, 19)),
        # The schedule is out, nothing played.
        ({"season": "2027", "season_type": "off", "week": 0}, -100, (2027, 1)),
    ],
)
def test_with_no_games_that_week_the_nearest_is_shown(
    server: Any, fake_sleeper: FakeSleeperAPI, state: dict[str, Any], days: int, shown: Any
) -> None:
    api, lines, _, auth = server
    fake_sleeper.responses["/state/nfl"] = state
    lines.at = SUNDAY + timedelta(days=days)
    answer = api.get("/api/v1/picks", headers=auth["ann"])
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert (body["season"], body["week"]) == shown


def test_the_week_and_who_is_favored(server: Any) -> None:
    api, _, _, auth = server
    body = api.get("/api/v1/picks", headers=auth["ann"]).json()
    assert (body["season"], body["week"], body["weeks"]) == (2027, 1, [1, 2, 19])
    games = _games(body)
    assert list(games) == ["KC@BUF", "DAL@NYG", "SF@SEA"]
    assert (games["DAL@NYG"]["favorite"], games["DAL@NYG"]["by"]) == ("NYG", 3.0)
    assert (games["SF@SEA"]["favorite"], games["SF@SEA"]["by"]) == ("SF", 2.5)
    assert games["KC@BUF"]["winner"] == "KC"
    assert not games["KC@BUF"]["open"]
    assert games["DAL@NYG"]["open"]


def test_a_pick_one_second_before_and_after_kickoff(server: Any) -> None:
    api, lines, _, auth = server
    lines.at = SUNDAY - timedelta(seconds=1)
    early = api.put(URL, json=_pick("DAL@NYG", "DAL"), headers=auth["ann"])
    assert early.status_code == 200, early.text
    assert _games(early.json())["DAL@NYG"]["pick"] == "DAL"
    lines.at = SUNDAY + timedelta(seconds=1)
    late = api.put(URL, json=_pick("DAL@NYG", "NYG"), headers=auth["ann"])
    assert late.status_code == 409
    assert late.json()["detail"] == "This game has started."
    assert _games(api.get(URL, headers=auth["ann"]).json())["DAL@NYG"]["pick"] == "DAL"


def test_a_kickoff_that_moved_earlier_is_the_one_that_counts(server: Any) -> None:
    api, lines, clock, auth = server
    lines.at = SUNDAY - timedelta(hours=2)
    clock.live[1] = [NflGame("DAL", "NYG", SUNDAY - timedelta(hours=3), "before")]
    refused = api.put(URL, json=_pick("DAL@NYG", "DAL"), headers=auth["ann"])
    assert refused.status_code == 409


def test_one_sure_game_that_cannot_be_moved_once_it_has_started(server: Any) -> None:
    api, lines, _, auth = server
    body = {
        "picks": [{"game": "DAL@NYG", "side": "DAL"}, {"game": "SF@SEA", "side": "SF"}],
        "sure": "DAL@NYG",
        "setSure": True,
    }
    assert api.put(URL, json=body, headers=auth["ann"]).status_code == 200
    moved = api.put(URL, json={"sure": "SF@SEA", "setSure": True}, headers=auth["ann"])
    assert [g["id"] for g in moved.json()["games"] if g["sure"]] == ["SF@SEA"]
    lines.games[2] = _game(1, "SF", "SEA", at=SUNDAY + timedelta(hours=4))
    api.put(URL, json={"sure": "DAL@NYG", "setSure": True}, headers=auth["ann"])
    lines.at = SUNDAY + timedelta(minutes=1)
    late = api.put(URL, json={"sure": "SF@SEA", "setSure": True}, headers=auth["ann"])
    assert late.status_code == 409
    # Taking a pick back takes its sure mark with it.
    lines.at = SUNDAY - timedelta(days=1)
    gone = api.put(URL, json=_pick("DAL@NYG", None), headers=auth["ann"]).json()
    assert not any(g["sure"] for g in gone["games"])


def test_two_devices_both_count_and_another_account_sees_nothing(server: Any) -> None:
    api, _, _, auth = server
    api.put(URL, json=_pick("DAL@NYG", "DAL"), headers=auth["ann"])
    api.put(URL, json=_pick("SF@SEA", "SEA"), headers=auth["ann"])
    mine = _games(api.get(URL, headers=auth["ann"]).json())
    assert (mine["DAL@NYG"]["pick"], mine["SF@SEA"]["pick"]) == ("DAL", "SEA")
    theirs = api.get(URL, headers=auth["bo"]).json()
    assert not any(g["pick"] for g in theirs["games"])


def test_a_week_by_hand_with_a_tie_a_postponed_game_and_a_missed_one(server: Any) -> None:
    api, lines, clock, auth = server
    lines.games += [_game(1, "LA", "ARI"), _game(1, "GB", "CHI")]
    final = lines.games[0]
    lines.games[0] = _game(1, "KC", "BUF", at=final.kickoff)
    lines.at = SUNDAY - timedelta(days=4)
    body = {
        "picks": [
            {"game": "KC@BUF", "side": "KC"},  # right, and the sure one
            {"game": "DAL@NYG", "side": "DAL"},  # tie
            {"game": "SF@SEA", "side": "SEA"},  # wrong: the favorite SF won
            {"game": "LA@ARI", "side": "LA"},  # postponed
        ],
        "sure": "KC@BUF",
        "setSure": True,
    }
    assert api.put(URL, json=body, headers=auth["ann"]).status_code == 200
    lines.at = SUNDAY + timedelta(days=2)
    lines.games[0] = final
    clock.live[1] = [
        NflGame("DAL", "NYG", SUNDAY, "over", None, 20, 20),
        NflGame("SF", "SEA", SUNDAY, "over", None, 24, 10),
        NflGame("LA", "ARI", SUNDAY, "postponed"),
    ]
    out = api.get(URL, headers=auth["ann"]).json()
    games = _games(out)
    assert games["DAL@NYG"]["winner"] == "tie"
    assert games["LA@ARI"]["winner"] is None
    assert games["LA@ARI"]["pick"] == "LA"
    assert games["GB@CHI"]["pick"] is None
    # KC was not favored (BUF by 3); SF was.
    expected = {"right": 1, "of": 2, "points": 2, "favoriteRight": 1}
    assert out["thisWeek"] == expected
    assert out["seasonTally"] == expected
    assert out["longestRun"] == 1


def test_the_playoffs_and_a_week_without_games(server: Any) -> None:
    api, _, _, auth = server
    put = api.put("/api/v1/picks/2027/19", json=_pick("BUF@KC", "KC"), headers=auth["ann"])
    assert put.status_code == 200
    assert api.get("/api/v1/picks/2027/7", headers=auth["ann"]).status_code == 404
    assert api.put("/api/v1/picks/2026/1", json={}, headers=auth["ann"]).status_code == 409


def test_a_team_that_is_not_in_the_game_is_refused(server: Any) -> None:
    api, _, _, auth = server
    for body in (_pick("DAL@NYG", "KC"), _pick("KC@SF", "KC"), {"sure": "KC@SF", "setSure": True}):
        assert api.put(URL, json=body, headers=auth["ann"]).status_code == 422


def test_deleting_the_account_drops_the_picks(server: Any) -> None:
    api, _, _, auth = server
    api.put(URL, json=_pick("DAL@NYG", "DAL"), headers=auth["ann"])
    gone = api.request("DELETE", "/api/v1/account", headers=auth["ann"], json={"confirm": "ann"})
    assert gone.status_code == 200, gone.text
    assert api.app.state.picks.season("account:1", 2027) == {}


def test_the_longest_run_goes_on_over_a_tie_and_a_missed_game() -> None:
    games = [Decided(str(n), None if n == 2 else "A", "A") for n in range(6)]
    picks = WeekPicks({"0": "A", "1": "A", "2": "A", "4": "A", "5": "B"})
    count, run = tally([(picks, games)])
    assert (count.right, count.of, run) == (3, 4, 3)


def test_the_file_is_sealed_and_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "picks.sqlite3"
    key = DataKey("k" * 44)
    store = PickStore(path, key=key)
    store.change("a", 2027, 1, lambda _: WeekPicks({"DAL@NYG": "DAL"}, "DAL@NYG"))
    assert store.season("a", 2027)[1].sure == "DAL@NYG"
    assert b"DAL@NYG" not in path.read_bytes()
    monkeypatch.setattr("ontheclock.picks.MAX_WEEKS", 1)
    with pytest.raises(PickLimitError):
        store.change("a", 2027, 2, lambda kept: kept)
    store.close()
    other = PickStore(path)
    assert other.season("a", 2027)[1] == NO_PICKS
    assert other.delete_account("a") == 1
    other.close()


def test_the_schedule_file_keeps_playoffs_and_results() -> None:
    row = {
        "season": "2027",
        "week": "19",
        "gameday": "2028-01-15",
        "gametime": "16:30",
        "away_team": "BUF",
        "home_team": "KC",
        "spread_line": "NA",
        "result": "-3",
    }
    (game,) = parse_games([row, {**row, "season": "2026"}], 2027)
    assert (game.week, game.spread, game.result) == (19, None, -3.0)
