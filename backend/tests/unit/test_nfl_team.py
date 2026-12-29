"""A club's depth chart: the pure order of it, and the route that serves it."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.adapters.espn.players import SleeperIndex, SleeperPlayer
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.main import create_app
from ontheclock.nfl_team import GROUPS, defense_of, depth_of
from ontheclock.sessions.depth_chart import Condition, condition_chart
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.waivers.matchup import Game, Slate, WeekLines

SOON = datetime(2099, 9, 13, 17, tzinfo=UTC)


def _player(
    player_id: str,
    name: str,
    team: str = "KC",
    position: Position | None = Position.RB,
    **ids: Any,
) -> SleeperPlayer:
    return SleeperPlayer(
        player_id=player_id,
        name=name,
        position=position,
        team=team,
        espn_id=ids.get("espn_id"),
        birth_date=None,
        yahoo_id=ids.get("yahoo_id"),
    )


def _chart(
    *spots: tuple[str, str, int], hurt: Mapping[str, str] | None = None, team: str = "KC"
) -> dict[str, list[tuple[str, int, str | None, bool]]]:
    """The groups for players given as ``(id, spot, place)``."""
    players = {pid: _player(pid, pid, team) for pid, _, _ in spots}
    depth = {pid: (spot, place) for pid, spot, place in spots}
    conditions = {pid: Condition(word) for pid, word in (hurt or {}).items()}
    return {
        g.position: [(s.player_id, s.place, s.injury, s.next_up) for s in g.players]
        for g in depth_of(team, players, depth, conditions)
    }


def test_every_position_is_there_in_order_even_with_nobody_at_it() -> None:
    found = _chart(("q", "QB", 1))
    assert tuple(found) == GROUPS
    assert found["K"] == []


def test_gaps_in_the_list_are_closed() -> None:
    found = _chart(("a", "RB", 1), ("b", "RB", 2), ("c", "RB", 5), ("d", "RB", 9))
    assert [(pid, place) for pid, place, _, _ in found["RB"]] == [
        ("a", 1),
        ("b", 2),
        ("c", 3),
        ("d", 4),
    ]


def test_the_three_receiver_spots_are_one_by_place_then_name() -> None:
    found = _chart(
        ("zed", "LWR", 1),
        ("amy", "SWR", 1),
        ("bo", "RWR", 2),
        ("cy", "LWR", 2),
        ("dee", "RWR", 1),
    )
    assert [pid for pid, *_ in found["WR"]] == ["amy", "dee", "zed", "bo", "cy"]


def test_returners_and_the_line_are_left_out() -> None:
    assert _chart(("k", "KR", 1), ("g", "LG", 1), ("p", "PR", 1)) == {}


def test_nobody_is_next_up_while_the_starter_plays() -> None:
    found = _chart(("a", "RB", 1), ("b", "RB", 2), hurt={"a": "Questionable", "b": "Out"})
    assert [up for *_, up in found["RB"]] == [False, False]


@pytest.mark.parametrize("word", ["Out", "IR", "PUP", "Sus", "Doubtful"])
def test_the_first_healthy_man_is_next_up_when_the_starter_is_out(word: str) -> None:
    found = _chart(
        ("a", "RB", 1),
        ("b", "RB", 2),
        ("c", "RB", 3),
        hurt={"a": word, "b": "IR"},
    )
    assert [(pid, up) for pid, _, _, up in found["RB"]] == [
        ("a", False),
        ("b", False),
        ("c", True),
    ]


def test_all_hurt_marks_nobody() -> None:
    found = _chart(("a", "TE", 1), ("b", "TE", 2), hurt={"a": "Out", "b": "Out"})
    assert not any(up for *_, up in found["TE"])


def test_a_receiver_starter_out_marks_the_first_man_who_is_not_a_starter() -> None:
    found = _chart(
        ("a", "LWR", 1),
        ("b", "RWR", 1),
        ("c", "SWR", 1),
        ("d", "LWR", 2),
        hurt={"b": "Out"},
    )
    assert [pid for pid, *_, up in found["WR"] if up] == ["d"]


def test_a_hurt_reserve_alone_at_a_receiver_spot_is_not_a_starter_out() -> None:
    found = _chart(
        ("a", "LWR", 1),
        ("b", "LWR", 3),
        ("deep", "RWR", 7),
        ("c", "SWR", 2),
        hurt={"deep": "IR"},
    )
    assert not any(up for *_, up in found["WR"])


def test_a_healthy_man_sharing_first_place_means_the_spot_has_its_starter() -> None:
    found = _chart(("a", "QB", 1), ("b", "QB", 1), ("c", "QB", 3), hurt={"a": "Out"})
    assert not any(up for *_, up in found["QB"])


def test_a_room_numbered_from_two_still_has_a_starter() -> None:
    found = _chart(("a", "QB", 2), ("b", "QB", 3), ("c", "QB", 4), hurt={"a": "IR", "b": "IR"})
    assert [pid for pid, *_, up in found["QB"] if up] == ["c"]


def test_at_most_six_a_position() -> None:
    found = _chart(*((f"p{n}", "RB", n) for n in range(1, 9)))
    assert len(found["RB"]) == 6


def test_the_practice_squad_and_other_clubs_are_left_out() -> None:
    players = {
        "a": _player("a", "a"),
        "ps": _player("ps", "ps"),
        "gone": _player("gone", "gone", "SF"),
    }
    depth = {"a": ("RB", 1), "ps": ("RB", 2), "gone": ("RB", 3), "unknown": ("RB", 4)}
    conditions = {"ps": Condition(practice_squad=True)}
    rb = depth_of("KC", players, depth, conditions)[1]
    assert [s.player_id for s in rb.players] == ["a"]


def test_a_club_with_no_chart_has_no_groups() -> None:
    assert depth_of("KC", {}, {}, {}) == ()


def test_the_defense_is_the_clubs_own_entry() -> None:
    players = {
        "KC": _player("KC", "KC D/ST", position=Position.DEF),
        "SF": _player("SF", "SF D/ST", "SF", Position.DEF),
    }
    assert defense_of("SF", players) == "SF"
    assert defense_of("NE", players) is None


def test_injury_words_and_parts_are_read_from_the_list() -> None:
    payload = {
        "1": {"injury_status": "Questionable", "injury_body_part": "Knee", "status": "Active"},
        "2": {"status": "Injured Reserve"},
        "3": {"status": "Practice Squad", "injury_body_part": "Toe"},
        "4": {"status": "Active", "injury_status": "  "},
        "5": {"injury_status": 7},
        "6": "odd",
        7: {"injury_status": "Out"},
    }
    assert condition_chart(payload) == {
        "1": Condition("Questionable", "Knee"),
        "2": Condition("IR"),
        "3": Condition(practice_squad=True),
    }
    assert condition_chart(None) == {}


async def test_the_held_list_has_the_injuries_and_when_it_was_read() -> None:
    entry = {"position": "RB", "team": "KC", "full_name": "A B", "injury_status": "Out"}

    async def fetch() -> Any:
        return {"1": entry}

    held = SleeperPlayerList(fetch, PlayerListLimits(min_players=1))
    assert held.conditions() == {}
    assert held.seen_at is None
    await held.index()
    assert held.conditions() == {"1": Condition("Out")}
    assert held.seen_at is not None
    await held.close()


class Lines:
    """A schedule: from week 3, the Chiefs play each week but week 5."""

    def __init__(self, byes: bool = True) -> None:
        self._byes = byes

    async def upcoming(self) -> Slate:
        return Slate(2026, 3, {})

    async def byes(self, season: int) -> Mapping[str, int] | None:
        return {"KC": 5, "LAR": 8} if self._byes else None

    async def week(self, season: int, week: int) -> WeekLines:
        kickoff = SOON + timedelta(weeks=week - 3)
        games = (
            {}
            if week == 5
            else {
                "KC": Game(None, None, week % 2 == 0, kickoff),
                "SF": Game(None, None, week % 2 != 0, kickoff),
            }
        )
        return WeekLines(games, SOON)


class NoLines:
    async def upcoming(self) -> None:
        return None


def _held(players: Mapping[str, SleeperPlayer], depth: Mapping[str, Any]) -> Any:
    return SimpleNamespace(
        positions=lambda: players,
        depth=lambda: depth,
        conditions=lambda: {"4": Condition("Out", "Ankle")},
        seen_at=datetime(2026, 9, 12, 12, tzinfo=UTC),
    )


def _get(team: str, held: Any = None, lines: Any = None) -> Any:
    app = create_app(Settings(environment="test", api_requests_per_minute=100_000))
    with TestClient(app) as api:
        app.state.sleeper_players = held
        app.state.game_lines = lines or NoLines()
        return api.get(f"/api/v1/nfl/teams/{team}")


def test_an_unknown_club_is_not_found() -> None:
    assert _get("XYZ").status_code == 404


def test_a_list_not_yet_read_says_so() -> None:
    body = _get("KC").json()
    assert body == {
        "team": "KC",
        "positions": [],
        "defenseId": None,
        "games": [],
        "bye": None,
        "readAt": None,
        "offSeason": None,
    }


def test_the_answer_has_the_chart_the_games_and_the_bye() -> None:
    players = SleeperIndex(
        [
            _player("4", "A B", espn_id=44, yahoo_id=444),
            _player("5", "C D"),
            _player("KC", "KC D/ST", position=Position.DEF),
        ]
    ).players
    held = _held(players, {"4": ("RB", 1), "5": ("RB", 2)})
    response = _get("kc", held, Lines())
    assert response.status_code == 200, response.text
    body = response.json()
    rb = body["positions"][1]
    assert rb["position"] == "RB"
    assert rb["players"][0] == {
        "playerId": "4",
        "name": "A B",
        "place": 1,
        "injury": "Out",
        "bodyPart": "Ankle",
        "nextUp": False,
        "espnId": 44,
        "yahooId": 444,
    }
    assert rb["players"][1]["nextUp"] is True
    assert body["defenseId"] == "KC"
    assert body["readAt"] == "2026-09-12T12:00:00Z"
    assert body["bye"] == 5
    assert [(g["week"], g["opponent"], g["home"]) for g in body["games"]] == [
        (3, "SF", False),
        (4, "SF", True),
        (6, "SF", True),
        (7, "SF", False),
    ]


@pytest.mark.parametrize(
    ("asked", "code"),
    [("LA", "LAR"), ("STL", "LAR"), ("WSH", "WAS"), ("JAC", "JAX"), ("oak", "LV"), ("SD", "LAC")],
)
def test_clubs_that_moved_or_have_two_codes(asked: str, code: str) -> None:
    assert _get(asked).json()["team"] == code


def test_byes_that_cant_be_read_leave_the_bye_out() -> None:
    body = _get("KC", lines=Lines(byes=False)).json()
    assert body["bye"] is None
