"""The Monday mock (issue #3045): a league drafted once a week with the same luck, so that
only the players' places on the list change it."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import time_machine
from fastapi.testclient import TestClient

from ontheclock.accounts import AccountStore
from ontheclock.api import monday as monday_api
from ontheclock.practice.luck import ROWS, SteadyLuck
from ontheclock.practice.monday import (
    Follow,
    Listed,
    MondayDraft,
    MondayPick,
    Seat,
    difference,
    next_play,
    week_of,
)
from ontheclock.practice.monday_store import (
    MAX_WEEKS,
    MONDAY_FILE,
    MondayLimitError,
    MondayStore,
)
from ontheclock.prediction.models import LogitMixture, load_model, save_model
from ontheclock.sealing import DataKey
from tests.conftest import FakeSleeperAPI
from tests.prediction_helpers import POSITION_CYCLE, write_sleeper_models
from tests.unit.test_api import serve_projections
from tests.unit.test_api_practice import LEAGUE, PRACTICE, espn_snapshot, practice_api
from tests.unit.test_league_copies import DATA_KEY

ROUTE = f"{PRACTICE}/monday"
MONDAY = datetime(2027, 3, 8, 15, tzinfo=UTC)  # 10 AM Eastern
IDS = ["4984", *[str(5000 + i) for i in range(300)]]
Headers = dict[str, str]
SEES_PLACES = "site_average_picks=all"
Places = Mapping[str, float]


def rows(moved: Places | None = None) -> list[dict[str, Any]]:
    """The platform's list and projections: the best player first, but for ``moved``."""
    out = []
    for i, pid in enumerate(IDS):
        place = (moved or {}).get(pid, float(i + 1))
        out.append(
            {
                "player_id": pid,
                "player": {
                    "position": POSITION_CYCLE[i % len(POSITION_CYCLE)],
                    "first_name": "Player",
                    "last_name": pid,
                },
                "stats": {
                    "pts_std": 300.0 - 0.7 * i,
                    "rec": 30.0,
                    **dict.fromkeys(("adp_ppr", "adp_half_ppr", "adp_std", "adp_2qb"), place),
                },
                "season": "2027",
                "company": "madeup",
            }
        )
    return out


@pytest.fixture
def people(tmp_path: Path) -> list[Headers]:
    with AccountStore(tmp_path / "accounts.sqlite3", key=DataKey(DATA_KEY)) as store:
        return [{"Authorization": f"Bearer {store.create(n)[1]}"} for n in ("jake", "sam")]


@pytest.fixture
def server(fake_sleeper: FakeSleeperAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    fake_sleeper.load_scenario("league_snake_3rr")
    draft = dict(fake_sleeper.responses[f"/league/{LEAGUE}/drafts"][0])
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [draft | {"status": "pre_draft"}]
    monkeypatch.setattr(monday_api, "START_AFTER_SECONDS", 0.05)
    monkeypatch.setattr(monday_api, "LOOK_EVERY_SECONDS", 0.05)

    @contextmanager
    def run(at: datetime, moved: Places | None = None, **more: object) -> Iterator[TestClient]:
        """The server at ``at`` with this list; each start is a new folder of models."""
        serve_projections(fake_sleeper, rows(moved))
        folder = tmp_path / f"run{time.monotonic_ns()}"
        settings = {
            "accounts_db": tmp_path / "accounts.sqlite3",
            "api_token": None,
            "data_key": DATA_KEY,
            "advice_projections": "sleeper",
            **more,
        }
        with time_machine.travel(at, tick=True), practice_api(folder, **settings) as client:
            client.app.state.first_rounds._quiet = 0.01  # type: ignore[attr-defined]
            client.app.state.first_rounds._pause = 0.0  # type: ignore[attr-defined]
            yield client

    return run


def on(client: TestClient, who: Headers, **body: object) -> dict[str, Any]:
    said = client.put(
        ROUTE, json={"platform": "sleeper", "league": LEAGUE, "team": "4", **body}, headers=who
    )
    assert said.status_code == 200, said.text
    return said.json()  # type: ignore[no-any-return]


def seen(client: TestClient, who: Headers, **query: object) -> dict[str, Any]:
    params: dict[str, Any] = {"platform": "sleeper", "league": LEAGUE, **query}
    said = client.get(ROUTE, params=params, headers=who)
    assert said.status_code == 200, said.text
    return said.json()  # type: ignore[no-any-return]


def downloaded(client: TestClient, who: Headers) -> str:
    said = client.get("/api/v1/account/data", headers=who)
    assert said.status_code == 200, said.text
    return json.dumps(said.json(), separators=(",", ":"))


def after(
    client: TestClient,
    who: Headers,
    wanted: Callable[[dict[str, Any]], bool] = lambda got: got["state"] == "ready",
    **query: object,
) -> dict[str, Any]:
    end = time.monotonic() + 60
    got: dict[str, Any] = {}
    while time.monotonic() < end:
        got = seen(client, who, **query)
        if wanted(got):
            return got
        time.sleep(0.05)
    raise AssertionError(f"never got there: {got['state']} {got['message']}")


def board(got: dict[str, Any]) -> list[tuple[int, str, str]]:
    return [(p["pickNo"], p["team"], p["playerId"]) for p in got["draft"]["picks"]]


# ------------------------------------------------------------------------- whole weeks


@pytest.mark.timeout(240)  # several whole drafts of real advice
def test_only_the_list_changes_the_draft(server: Any, people: list[Headers]) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        assert seen(client, jake)["state"] == "off"
        on(client, jake)
        first = after(client, jake)
        assert first["changes"] is None
        assert first["weeks"] == ["2027-03-08"]
        teams = len(first["draft"]["seats"])
        assert len(first["draft"]["picks"]) == teams * first["draft"]["rounds"]
        assert first["draft"]["order"] == "set"
        assert first["draft"]["me"] == "4"

    # The same list a week later: the same draft, pick for pick.
    with server(MONDAY + timedelta(days=7)) as client:
        second = after(client, jake)
        assert board(second) == board(first)
        assert second["changes"] == {
            "since": "2027-03-08", "replayed": False, "yours": [], "moved": [],
        }  # fmt: skip
        assert second["weeks"] == ["2027-03-15", "2027-03-08"]

    # One player goes from 31 to 19, nothing else: he is the first thing named.
    him = IDS[30]
    with server(MONDAY + timedelta(days=14), {him: 19.0}, features=SEES_PLACES) as client:
        third = after(client, jake)
        changes = third["changes"]
        assert changes["since"] == "2027-03-15"
        assert [m["playerId"] for m in changes["moved"]] == [him]
        (moved,) = changes["moved"]
        assert (moved["fromPlace"], moved["toPlace"]) == (31.0, 19.0)
        assert moved["nowPick"] < moved["wasPick"]
        assert board(third) != board(first)
        for changed in changes["yours"]:
            assert changed["because"]["playerId"] == him
        assert '"fromPlace":31.0' in downloaded(client, jake)

    # Someone who may not see Sleeper's average picks (#2918): the same answer without them.
    with server(MONDAY + timedelta(days=14), {him: 19.0}) as client:
        theirs = after(client, jake)["changes"]
        gone = {"fromPlace": None, "toPlace": None}
        assert theirs["moved"] == [{**moved, **gone}]
        assert theirs["yours"] == [
            {**one, "because": {**one["because"], **gone}} for one in changes["yours"]
        ]
        kept = downloaded(client, jake)
        assert '"fromPlace":null' in kept
        assert '"fromPlace":31.0' not in kept
        assert '"toPlace":19.0' not in kept
        # An older week, and where one player went each week.
        assert board(seen(client, jake, week="2027-03-08")) == board(first)
        weeks = seen(client, jake, player=him)["player"]
        assert [w["pick"]["pickNo"] for w in weeks] == [
            moved["nowPick"], moved["wasPick"], moved["wasPick"],
        ]  # fmt: skip


@pytest.mark.timeout(240)
def test_a_player_moving_late_changes_nothing_early(server: Any, people: list[Headers]) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        first = after(client, jake)
    teams = len(first["draft"]["seats"])
    late = 8 * teams + 6
    with server(MONDAY + timedelta(days=7), {IDS[late - 1]: late - 5.5}) as client:
        second = after(client, jake)
    early = [pick for pick in board(first) if pick[0] <= 6 * teams]
    assert [pick for pick in board(second) if pick[0] <= 6 * teams] == early


@pytest.mark.timeout(240)
def test_a_new_pick_model_drafts_last_weeks_list_again(
    server: Any, people: list[Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        first = after(client, jake)

    def other_model(folder: Path) -> Path:
        write_sleeper_models(folder)
        model = load_model(folder / "archetypes.json")
        assert isinstance(model, LogitMixture)
        changed = LogitMixture(
            components=model.components,
            log_prior=np.log([0.2, 0.8]),
            autopick=model.autopick,
            name=model.name,
        )
        save_model(changed, folder / "archetypes.json")
        return folder

    monkeypatch.setattr("tests.unit.test_api_practice.write_sleeper_models", other_model)
    with server(MONDAY + timedelta(days=7)) as client:
        second = after(client, jake)
        assert board(second) != board(first)
        # Nothing on the list moved, so nothing is said to have changed.
        assert second["changes"] == {
            "since": "2027-03-08", "replayed": True, "yours": [], "moved": [],
        }  # fmt: skip


@pytest.mark.timeout(240)
def test_a_changed_league_drafts_last_weeks_list_again(
    server: Any, people: list[Headers], fake_sleeper: FakeSleeperAPI
) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        first = after(client, jake)
    (draft,) = fake_sleeper.responses[f"/league/{LEAGUE}/drafts"]
    fewer = {**draft["settings"], "rounds": draft["settings"]["rounds"] - 1}
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [draft | {"settings": fewer}]
    with server(MONDAY + timedelta(days=7)) as client:
        second = after(client, jake)
    assert second["draft"]["rounds"] == first["draft"]["rounds"] - 1
    assert second["changes"] == {
        "since": "2027-03-08", "replayed": True, "yours": [], "moved": [],
    }  # fmt: skip


@pytest.mark.timeout(240)
def test_a_live_draft_in_the_middle_changes_no_pick(server: Any, people: list[Headers]) -> None:
    jake, sam = people
    with server(MONDAY) as client:
        jobs = client.app.state.first_rounds
        looks = [0]

        def busy() -> bool:
            looks[0] += 1
            return looks[0] % 25 == 0

        on(client, jake)
        first = after(client, jake)
        jobs._busy = busy
        on(client, sam)
        assert board(after(client, sam)) == board(first)
        assert looks[0] > 100


@pytest.mark.timeout(120)
def test_it_waits_for_a_live_draft_and_is_played_once_a_week(
    server: Any, people: list[Headers]
) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        jobs = client.app.state.first_rounds
        live = [True]
        jobs._busy = lambda: live[0]
        on(client, jake)
        after(client, jake, lambda got: got["state"] == "playing")
        time.sleep(0.2)
        assert seen(client, jake)["weeks"] == []
        live[0] = False
        first = after(client, jake)
        played = first["draft"]["playedAt"]
        time.sleep(0.3)  # several more looks
        assert seen(client, jake)["draft"]["playedAt"] == played
    # Sunday, and early on Monday: still last week's.
    with server(MONDAY + timedelta(days=6, hours=17)) as client:  # 5 AM Eastern less an hour
        time.sleep(0.3)
        got = seen(client, jake)
        assert (got["state"], got["weeks"]) == ("ready", ["2027-03-08"])


@pytest.mark.timeout(120)
def test_another_team_has_this_weeks_draft_played_again(server: Any, people: list[Headers]) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        after(client, jake)
        assert on(client, jake)["state"] == "ready"  # nothing changed
        on(client, jake, team="5")
        got = after(client, jake)
        assert got["draft"]["me"] == "5"
        assert got["weeks"] == ["2027-03-08"]


@pytest.mark.timeout(240)
def test_another_team_later_on_still_says_what_changed(server: Any, people: list[Headers]) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        after(client, jake)
    with server(MONDAY + timedelta(days=7)) as client:
        assert after(client, jake)["changes"]["since"] == "2027-03-08"
        on(client, jake, team="5")
        got = after(client, jake, lambda got: got["draft"]["me"] == "5")
        assert got["weeks"] == ["2027-03-15", "2027-03-08"]
        changes = got["changes"]
        # Last Monday's list is drafted again for the new team: only news counts as a change.
        assert changes["since"] == "2027-03-08"
        assert (changes["replayed"], changes["yours"], changes["moved"]) == (True, [], [])


@pytest.mark.timeout(120)
def test_the_real_draft_ends_it_and_the_last_mock_stays(
    server: Any, people: list[Headers], fake_sleeper: FakeSleeperAPI
) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        on(client, jake)
        first = after(client, jake)
    drafts = fake_sleeper.responses[f"/league/{LEAGUE}/drafts"]
    held = drafts[0] | {"status": "complete", "season": "2027"}
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [held]
    with server(MONDAY + timedelta(days=7)) as client:
        got = after(client, jake, lambda got: got["state"] == "ended")
        assert board(got) == board(first)
        assert got["nextPlay"] is None


# --------------------------------------------------------------------- whose, and where


@pytest.mark.timeout(120)
def test_it_is_the_accounts_own_and_goes_when_switched_off(
    server: Any, people: list[Headers], tmp_path: Path
) -> None:
    jake, sam = people
    where = {"platform": "sleeper", "league": LEAGUE}
    with server(MONDAY) as client:
        on(client, jake)
        after(client, jake)
        assert seen(client, sam)["state"] == "off"
        assert client.delete(ROUTE, params=where, headers=sam).status_code == 204
        assert seen(client, jake)["state"] == "ready"
        raw = (tmp_path / MONDAY_FILE).read_bytes()
        assert LEAGUE.encode() not in raw
        assert b"Player 5000" not in raw
        exported = client.get("/api/v1/account/data", headers=jake)
        assert exported.status_code == 200
        assert client.delete(ROUTE, params=where, headers=jake).status_code == 204
        assert seen(client, jake)["state"] == "off"
    with closing(sqlite3.connect(tmp_path / MONDAY_FILE)) as db:
        for ask in (
            "SELECT COUNT(*) FROM monday_leagues",
            "SELECT COUNT(*) FROM monday_lists",
            "SELECT COUNT(*) FROM monday_weeks",
        ):
            assert db.execute(ask).fetchone() == (0,)


@pytest.mark.timeout(120)
def test_switched_off_while_it_is_played_nothing_is_kept(
    server: Any, people: list[Headers]
) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        store = client.app.state.monday_mocks
        jobs = client.app.state.first_rounds
        live = [True]
        jobs._busy = lambda: live[0]
        on(client, jake)
        after(client, jake, lambda got: got["state"] == "playing")
        client.delete(ROUTE, params={"platform": "sleeper", "league": LEAGUE}, headers=jake)
        live[0] = False
        worker = client.app.state.monday_worker
        end = time.monotonic() + 40
        while worker.playing is not None and time.monotonic() < end:
            time.sleep(0.05)
        assert worker.playing is None
        assert store.count(1) == 0


def test_two_leagues_an_account_and_only_with_one(server: Any, people: list[Headers]) -> None:
    jake = people[0]
    with server(MONDAY) as client:
        client.app.state.first_rounds._busy = lambda: True
        on(client, jake, league="1")
        on(client, jake, league="2")
        on(client, jake, league="2", slot=3)  # the same one again
        body = {"platform": "sleeper", "league": "3", "team": "4"}
        full = client.put(ROUTE, json=body, headers=jake)
        assert full.status_code == 409
        assert "2 leagues" in full.json()["detail"]
        no_team = {"platform": "sleeper", "league": "2"}
        assert client.put(ROUTE, json=no_team, headers=jake).status_code == 422
    with server(MONDAY, api_token="only-a-shared-key-0123456789") as client:
        shared = {"Authorization": "Bearer only-a-shared-key-0123456789"}
        assert client.put(ROUTE, json=body, headers=shared).status_code == 403


def test_what_cant_be_drafted_says_why(
    server: Any, people: list[Headers], fake_sleeper: FakeSleeperAPI
) -> None:
    jake = people[0]
    (draft,) = fake_sleeper.responses[f"/league/{LEAGUE}/drafts"]
    fake_sleeper.responses[f"/league/{LEAGUE}/drafts"] = [draft | {"type": "auction"}]
    with server(MONDAY) as client:
        on(client, jake)
        got = after(client, jake, lambda got: got["state"] == "failed")
        assert "snake" in got["message"]


@pytest.mark.timeout(120)
def test_an_espn_league_is_drafted_from_the_accounts_own_read(
    server: Any, people: list[Headers]
) -> None:
    jake, sam = people
    where: dict[str, Any] = {"platform": "espn", "league": "424242"}
    with server(MONDAY) as client:
        for who in people:
            on(client, who, **where, team=None)
        sent = client.post(
            "/api/v1/espn/leagues/424242/practice", json=espn_snapshot(), headers=jake
        )
        assert sent.status_code == 200
        on(client, jake, **where, team=None)  # asked again, now that it is there
        got = after(client, jake, **where)
        assert got["draft"]["me"] == "3"
        got = after(client, sam, lambda got: got["state"] == "failed", **where)
        assert "Open this league on ESPN" in got["message"]


# --------------------------------------------------------------------------- the parts


def test_the_week_begins_on_monday_at_five_eastern() -> None:
    def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> date:
        return week_of(datetime(year, month, day, hour, minute, tzinfo=UTC))

    assert at(2027, 1, 4, 9, 59) == date(2026, 12, 28)  # 4:59 AM
    assert at(2027, 1, 4, 10, 0) == date(2027, 1, 4)
    assert at(2027, 1, 11, 3) == date(2027, 1, 4)  # Sunday evening there
    assert at(2027, 7, 5, 9, 0) == date(2027, 7, 5)  # summer time
    assert next_play(datetime(2027, 1, 5, tzinfo=UTC)).isoformat() == "2027-01-11T05:00:00-05:00"


def test_each_number_belongs_to_a_player() -> None:
    ids = [str(n) for n in range(40)]
    moved = [ids[30], *ids[:30], *ids[31:]]
    one, two = SteadyLuck("a"), SteadyLuck("a")

    def noise(luck: SteadyLuck, names: list[str], runs: int = 1) -> Any:
        rng = luck.pick(3, 2, names) if runs == 1 else luck.odds(3, 2, names)
        out = np.empty((runs, len(names)), dtype=np.float32)
        rng.standard_exponential(dtype=np.float32, out=out)
        return out

    for runs in (1, 3000):
        a, b = noise(one, ids, runs), noise(two, moved, runs)
        assert np.array_equal(a[:, 30], b[:, 0])
        assert np.array_equal(a[:, :30], b[:, 1:31])
        assert not np.array_equal(a, noise(SteadyLuck("b"), ids, runs))
    assert dict(zip(ids, one.taste(ids), strict=True)) == dict(
        zip(moved, two.taste(moved), strict=True)
    )
    # Every seat's pick has a row of its own, and the numbers are the usual ones.
    assert not np.array_equal(noise(one, ids), one.pick(4, 2, ids)._table[:1])
    drawn = noise(one, ids, ROWS)
    assert abs(float(drawn.mean()) - 1) < 0.02
    assert abs(float(drawn.std()) - 1) < 0.03


def pick(no: int, team: str, player: str) -> MondayPick:
    return MondayPick(pick_no=no, round=(no + 1) // 2, team=team, player_id=player, name=player)


def draft(*players: str, week: date = date(2027, 3, 8)) -> MondayDraft:
    order = ["me", "you", "you", "me"]
    return MondayDraft(
        week=week,
        played_at=MONDAY,
        season="2027",
        points_season="2027",
        order="set",
        me="me",
        rounds=2,
        seats=[Seat(team="me", slot=1, name="Me"), Seat(team="you", slot=2, name="You")],
        picks=[pick(n, order[n - 1], p) for n, p in enumerate(players, start=1)],
    )


def test_a_changed_pick_names_the_move_behind_it() -> None:
    before = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 8.0, "e": 9.0}
    # Yours at pick 4 was d. d moved up and is gone at 2; you get c, who didn't move.
    changes = difference(
        draft("a", "d", "b", "c"),
        draft("a", "b", "c", "d"),
        before | {"d": 2.0},
        before,
        replayed=False,
    )
    (changed,) = changes.yours
    assert (changed.was.player_id, changed.now.player_id) == ("d", "c")
    assert changed.because is not None
    assert (changed.because.player_id, changed.because.now_team) == ("d", "you")
    # Neither of yours moved: the first other player to go elsewhere is behind it.
    changes = difference(
        draft("a", "e", "b", "c"),
        draft("a", "b", "c", "d"),
        {k: v for k, v in before.items() if k != "e"} | {"e": 2.0},
        before,
        replayed=False,
    )
    assert changes.yours[0].because is not None
    assert changes.yours[0].because.player_id == "e"
    assert changes.yours[0].because.was_pick is None
    # Nobody moved enough to say.
    changes = difference(
        draft("a", "b", "d", "c"), draft("a", "b", "c", "d"), before | {"d": 7.5}, before,
        replayed=False,
    )  # fmt: skip
    assert changes.yours[0].because is None
    assert changes.moved == []


def test_a_new_player_on_the_list_is_named_and_big_moves_come_first() -> None:
    before = {"a": 1.0, "b": 2.0, "c": 180.0, "d": 31.0}
    now = {"a": 1.0, "c": 160.0, "d": 19.0, "e": 5.0}
    changes = difference(draft("a", "e", "d", "c"), draft("a", "b", "d", "c"), now, before,
                         replayed=True)  # fmt: skip
    assert [m.player_id for m in changes.moved] == ["b", "e", "d", "c"]
    assert (changes.moved[0].to_place, changes.moved[1].from_place) == (None, None)


def follow(league: str = "7") -> Follow:
    return Follow(platform="sleeper", league=league, team="1", since=date(2027, 1, 1))


def test_the_store_keeps_forty_weeks_and_only_its_own_key_opens_it(tmp_path: Path) -> None:
    path, made_from = tmp_path / MONDAY_FILE, Listed(week=MONDAY.date(), mark="m", players=[])
    with closing(MondayStore(path, DataKey(DATA_KEY))) as store:
        assert not store.save(1, follow(), draft("a"), made_from)  # not on
        followed = follow()
        store.follow(1, followed)
        for n in range(MAX_WEEKS + 3):
            week = MONDAY.date() + timedelta(days=7 * n)
            assert store.save(1, followed, draft("a", week=week), made_from)
        weeks = store.weeks(1, "sleeper", "7")
        assert len(weeks) == MAX_WEEKS
        assert weeks[0] == week
        assert len(store.drafts(1, "sleeper", "7")) == MAX_WEEKS
        assert store.weeks(2, "sleeper", "7") == []
        store.follow(1, follow("8"))
        with pytest.raises(MondayLimitError):
            store.follow(1, follow("9"))
    with closing(MondayStore(path, DataKey("another key, quite long enough to be one"))) as store:
        assert store.follows() == []
        assert store.drafts(1, "sleeper", "7") == []
    with closing(MondayStore(path, DataKey(DATA_KEY))) as store:
        assert store.delete_account(1) == MAX_WEEKS + 2
        assert store.count(1) == 0


def test_only_the_settings_it_was_played_from_keep_a_draft(tmp_path: Path) -> None:
    week, made_from = MONDAY.date(), Listed(week=MONDAY.date(), mark="m", players=[])
    with closing(MondayStore(tmp_path / MONDAY_FILE, DataKey(DATA_KEY))) as store:
        first = follow()
        store.follow(1, first)
        store.follow(1, follow(), week)  # the same settings again
        assert store.save(1, first, draft("a", week=week), made_from)
        # Another team: this week's draft goes, and a late one from before isn't kept.
        other = follow().model_copy(update={"team": "5"})
        store.follow(1, other, week)
        assert store.weeks(1, "sleeper", "7") == []
        assert not store.save(1, first, draft("a", week=week), made_from)
        assert not store.end(1, first, "2027")
        # Off and on again with the same settings.
        store.drop(1, "sleeper", "7")
        assert not store.end(1, other, "2027")
        assert store.follows() == []
        again = follow().model_copy(update={"team": "5"})
        store.follow(1, again)
        assert not store.save(1, other, draft("a", week=week), made_from)
        assert store.end(1, again, "2027")
        ended = store.followed(1, "sleeper", "7")
        assert ended is not None
        assert ended.ended == "2027"
        # On again after the real draft: the last mock stays.
        store.follow(1, again.model_copy(update={"ended": None}))
        store.save(1, again, draft("a", week=week), made_from)
        store.end(1, again, "2027")
        store.follow(1, again, week)
        assert store.weeks(1, "sleeper", "7") == [week]


def test_without_a_data_key_nothing_is_written(tmp_path: Path) -> None:
    with closing(MondayStore(tmp_path / MONDAY_FILE)) as store:
        store.follow(1, follow())
        assert store.count(1) == 1
    assert not (tmp_path / MONDAY_FILE).exists()
