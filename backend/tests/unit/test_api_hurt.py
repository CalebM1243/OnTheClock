"""Who is hurt (issue #2078): both platforms' answers, the order, and the pieces' rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.api.hurt import espn_sides, sleeper_sides
from ontheclock.domain.enums import Position
from ontheclock.handcuffs.keeper import Team
from ontheclock.lineups.live import OVER
from ontheclock.waivers.defenders import Defender
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.hurt import FREE_LINE, Facts, Opponent, hurt
from ontheclock.waivers.live import LivePlayer
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import LEAGUE, PROJECTED, ROUTE, install, row
from tests.unit.test_api_player_view import (
    ESPN,
    KICKOFF,
    NOW,
    SCHEDULE,
    USER,
    Lines,
    _api,
    _espn_body,
    _espn_player,
)


def _player(pid: str, injury: str | None, per_game: float = 10.0, **extra: Any) -> LivePlayer:
    fields: dict[str, Any] = {
        "player_id": pid,
        "name": f"Player {pid}",
        "position": Position.RB,
        "team": "KC",
        "injury": injury,
        "this_week": per_game,
        "per_game": per_game,
    }
    return LivePlayer(**(fields | extra))


def _facts(*players: LivePlayer, **change: Any) -> Facts:
    context = SimpleNamespace(
        players={p.player_id: p for p in players},
        mine=frozenset({"m1", "m2"}),
        owners={"o1": "The Rivals", "t1": "Third Team"},
        view=SimpleNamespace(week=11),
    )
    made = Facts(
        context=context,  # type: ignore[arg-type]
        now=NOW,
        games=SCHEDULE,
        opponent=Opponent("The Rivals", frozenset({"o1"})),
        starters=frozenset({"m1"}),
        defenders={},
        body_parts={},
        handcuffs=(),
    )
    return replace(made, **change)


def test_groups_in_order_and_healthy_players_left_out() -> None:
    found = hurt(
        _facts(
            _player("f", "Out"),
            _player("t1", "Doubtful"),
            _player("o1", "Questionable"),
            _player("m2", "IR"),
            _player("m1", "Out"),
            _player("fine", None),
            _player("fine2", "Active"),
        )
    )
    assert [(h.player_id, h.group, h.owner) for h in found] == [
        ("m1", "mine", None),
        ("m2", "mine", None),
        ("o1", "opponent", "The Rivals"),
        ("t1", "others", "Third Team"),
        ("f", "free", None),
    ]
    assert [h.starter for h in found] == [True, False, False, False, False]


def test_without_an_opponent_everyone_else_is_one_group() -> None:
    found = hurt(_facts(_player("o1", "Out"), opponent=None))
    assert [h.group for h in found] == ["others"]


def test_my_starter_who_cannot_play_comes_first_then_the_worse_status() -> None:
    found = hurt(
        _facts(_player("m2", "Out", 30), _player("m1", "Out", 1), starters=frozenset({"m1"}))
    )
    assert [h.player_id for h in found] == ["m1", "m2"]
    found = hurt(_facts(_player("m2", "Out"), _player("m1", "Questionable")))
    assert [h.player_id for h in found] == ["m2", "m1"]


def test_a_game_that_is_over_goes_last_and_says_so() -> None:
    over = replace(SCHEDULE["KC"], kickoff=NOW - OVER)
    games = {**SCHEDULE, "KC": over}
    found = hurt(_facts(_player("m1", "Out"), _player("m2", "Out", team="BUF"), games=games))
    assert [(h.player_id, h.played) for h in found] == [("m2", False), ("m1", True)]
    assert found[0].kickoff == KICKOFF
    later = hurt(
        _facts(
            _player("m1", "Out"),
            games={"KC": replace(SCHEDULE["KC"], kickoff=NOW - timedelta(hours=1))},
        )
    )
    assert later[0].played is False  # his game is on


def test_a_bye_is_marked_and_is_not_an_injury_of_its_own() -> None:
    found = hurt(_facts(_player("m1", "Out", bye_week=11), _player("m2", None, bye_week=11)))
    assert [(h.player_id, h.bye) for h in found] == [("m1", True)]


def test_body_part_only_where_known_and_the_league_list_wins() -> None:
    found = hurt(
        _facts(
            _player("m1", "Out", body_part="Knee"),
            _player("m2", "Sus"),
            body_parts={"m1": "Ankle"},
        )
    )
    assert [(h.injury, h.body_part) for h in found] == [("Out", "Ankle"), ("Sus", None)]


def test_a_free_player_below_the_line_is_left_out() -> None:
    crowd = [_player(f"c{n}", None, 20.0) for n in range(FREE_LINE)]
    found = hurt(
        _facts(*crowd, _player("low", "Out", 5), _player("high", "Out", 20), _player("m1", "IR", 0))
    )
    assert [h.player_id for h in found] == ["m1", "high"]


def test_a_free_player_nobody_projects_is_left_out() -> None:
    assert hurt(_facts(_player("f", "IR", 0.0))) == []


def test_a_rostered_defender_the_projections_do_not_list() -> None:
    defender = Defender("Ed Rusher", "DL", "BUF", "Questionable", bye_week=7)
    found = hurt(_facts(defenders={"m2": defender, "nobody": defender}))
    assert [(h.player_id, h.name, h.group, h.kickoff) for h in found] == [
        ("m2", "Ed Rusher", "mine", KICKOFF)
    ]


def _cuffs(starter: str, backup: str) -> tuple[Team, ...]:
    return (Team("KC", "Kansas City", "", starter, backup),)


def test_a_starting_backs_handcuff_and_who_has_him() -> None:
    starter = _player("m1", "Out", name="Rex One")
    cuffs = _cuffs("Rex One", "Rex Two")
    for pid, said in (
        ("m2", ("yours", None)),
        ("t1", ("taken", "Third Team")),
        ("z", ("free", None)),
    ):
        backup = _player(pid, None, name="Rex Two")
        (found,) = hurt(_facts(starter, backup, handcuffs=cuffs))
        assert found.handcuff is not None
        assert (found.handcuff.status, found.handcuff.owner) == said
    (alone,) = hurt(_facts(starter, handcuffs=cuffs))
    assert alone.handcuff is None  # the backup isn't in the league's list
    other = _player("m1", "Out", name="Rex Three")
    (found,) = hurt(_facts(other, _player("m2", None, name="Rex Two"), handcuffs=cuffs))
    assert found.handcuff is None  # not the starter


def test_the_sides_of_a_sleeper_week() -> None:
    context = SimpleNamespace(mine=frozenset({"a", "b"}), owners={"x": "The Rivals"})
    matchups = [
        {"roster_id": 1, "matchup_id": 1, "players": ["a", "b"], "starters": ["a"]},
        {"roster_id": 2, "matchup_id": 1, "players": ["x"]},
    ]
    starters, opponent = sleeper_sides(context, matchups)  # type: ignore[arg-type]
    assert starters == {"a"}
    assert opponent == Opponent("The Rivals", frozenset({"x"}))
    bye = [{**matchups[0], "matchup_id": None}, matchups[1]]
    assert sleeper_sides(context, bye) == (frozenset({"a"}), None)  # type: ignore[arg-type]
    for nothing in (None, [], ["odd"], [{"players": ["z"]}]):
        assert sleeper_sides(context, nothing) == (frozenset(), None)  # type: ignore[arg-type]


def test_the_sides_of_an_espn_week() -> None:
    body = _espn_body()
    body["teams"][0]["starters"] = [1]
    body["opponentTeamId"] = 2
    starters, opponent = espn_sides(EspnWaiverSnapshot.model_validate(body), {2: "The Rivals"})
    assert starters == {"1"}
    assert opponent == Opponent("The Rivals", frozenset({"8"}))
    body["opponentTeamId"] = None
    assert espn_sides(EspnWaiverSnapshot.model_validate(body), {})[1] is None


# ---------------------------------------------------------------------- the routes


@pytest.fixture
def league(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    install(fake_sleeper)
    hurt_rows = [dict(r) for r in PROJECTED]
    for made in hurt_rows:
        if made["player_id"] == "theirs":
            made["player"] = {**made["player"], "injury_status": "Questionable"}
    hurt_rows.append(row("out_free", "Otto", "Out", "RB", 9, "Out"))
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        fake_sleeper.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(200, json=hurt_rows)
        )
    fake_sleeper.responses[f"/league/{LEAGUE}/matchups/11"] = [
        {"roster_id": 1, "matchup_id": 1, "players": ["q1", "r2"], "starters": ["r2"]},
        {"roster_id": 2, "matchup_id": 1, "players": ["theirs"], "starters": ["theirs"]},
    ]
    return fake_sleeper


def _get(api: TestClient, path: str, **params: Any) -> dict[str, Any]:
    response = api.get(path, params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_a_sleeper_league(league: FakeSleeperAPI) -> None:
    with _api(Lines(SCHEDULE)) as api:
        body = _get(api, f"{ROUTE}/hurt", **USER)
    assert (body["week"], body["opponent"], body["espnReadAt"]) == (11, "The Rivals", None)
    assert [(p["name"], p["group"], p["injury"]) for p in body["players"]] == [
        ("Rex Two", "mine", "Out"),
        ("Theo Theirs", "opponent", "Questionable"),
        ("Otto Out", "free", "Out"),
    ]
    first = body["players"][0]
    assert (first["starter"], first["kickoff"], first["played"]) == (
        True,
        KICKOFF.isoformat().replace("+00:00", "Z"),
        False,
    )


def test_a_sleeper_league_whose_matchups_cannot_be_read(league: FakeSleeperAPI) -> None:
    del league.responses[f"/league/{LEAGUE}/matchups/11"]
    with _api() as api:
        body = _get(api, f"{ROUTE}/hurt", **USER)
    assert body["opponent"] is None
    assert [p["group"] for p in body["players"]] == ["mine", "others", "free"]


class _Index:
    async def index(self, *, again: bool = False) -> SleeperIndex:
        return SleeperIndex([SleeperPlayer("theirs", "Theo Theirs", Position.WR, "KC", 8)])


def test_an_espn_league_shows_espns_status(league: FakeSleeperAPI) -> None:
    body = _espn_body(
        players=[
            _espn_player(1, 9, injuryStatus="OUT"),
            _espn_player(2, 5),
            _espn_player(8, 20, injuryStatus="QUESTIONABLE"),
        ],
        opponentTeamId=2,
    )
    with _api() as api:
        api.app.state.advice = SimpleNamespace(players=_Index())  # type: ignore[attr-defined]
        assert api.post(f"{ESPN}/waivers", json=body).status_code == 200
        answer = _get(api, f"{ESPN}/hurt")
    assert (answer["week"], answer["opponent"]) == (11, "The Rivals")
    assert answer["espnReadAt"] is not None
    assert [(p["playerId"], p["group"], p["injury"]) for p in answer["players"]] == [
        ("1", "mine", "Out"),
        ("8", "opponent", "Questionable"),
    ]


def test_an_espn_league_nobody_sent_is_a_404(league: FakeSleeperAPI) -> None:
    with _api() as api:
        assert api.get(f"{ESPN}/hurt").status_code == 404
