"""A free player on a bye this week can still be the best claim."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from ontheclock.adapters.sleeper.client import (
    DEFAULT_PROJECTIONS_URL,
    DEFAULT_WEEKLY_PROJECTIONS_URL,
)
from ontheclock.alerts_push.evening import _line as evening_line
from ontheclock.api.waivers import _move
from ontheclock.domain.enums import Position
from ontheclock.waivers.espn import EspnWaiverSnapshot, espn_advice
from ontheclock.waivers.live import LivePlayer, Trending, advise
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_waivers import ROUTE, _api, _row, league  # noqa: F401
from tests.unit.test_waiver_espn_locked import player


def test_the_moves_and_the_most_added_list_agree_on_a_player_with_a_bye(
    league: FakeSleeperAPI,  # noqa: F811
) -> None:
    def rows(star: float, games: int) -> list[dict[str, Any]]:
        mine = [("q1", "QB", 20), ("r1", "RB", 14), ("r2", "RB", 2), ("w1", "WR", 12)]
        return [
            *(_row(pid, position, points * games) for pid, position, points in mine),
            _row("star", "RB", star * games) | {"player": {"position": "RB", "team": "DET"}},
        ]

    # 18 points a game all season, and no game in week 10 (Sleeper lists him with 0).
    week, season = rows(0, 1), rows(18, 17)
    for base in (DEFAULT_WEEKLY_PROJECTIONS_URL, DEFAULT_PROJECTIONS_URL):
        league.router.get(url__startswith=f"{base}/projections/").mock(
            side_effect=lambda request: httpx.Response(
                200, json=week if "/2026/1" in str(request.url) else season
            )
        )
    league.responses["/state/nfl"] = {"season": "2026", "season_type": "regular", "week": 10}
    league.responses["/players/nfl/trending/add"] = [{"player_id": "star", "count": 900_000}]
    with _api() as api:
        body = api.get(ROUTE, params={"user": "me_user"}).json()
    [trend] = body["trending"]
    assert trend["worthClaim"]  # the same page says he is worth a claim ...
    assert "star" in [m["add"]["playerId"] for m in body["moves"]]  # ... and the moves don't


POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE)


@settings(max_examples=150, deadline=None)
@given(
    st.lists(
        st.tuples(st.sampled_from(POSITIONS), st.integers(0, 30), st.booleans()),
        min_size=8,
        max_size=14,
    ),
    st.integers(5, 14),
)
def test_no_most_added_player_is_worth_more_than_every_pickup(
    drawn: list[tuple[Position, int, bool]], week: int
) -> None:
    """Healthy players, some with no game this week, and no more free at a position
    than the pickups look at."""
    players = {
        f"p{n}": LivePlayer(
            f"p{n}", f"p{n}", position, "KC", None, 0.0 if off else float(points), float(points),
            bye_week=week if off else None,
        )
        for n, (position, points, off) in enumerate(drawn)
    }  # fmt: skip
    roster = list(players)[:6]
    free = list(players)[6:]
    assume(all(sum(players[p].position is x for p in free) <= 4 for x in POSITIONS))
    advice = advise(
        week=week, roster_positions=["QB", "RB", "WR", "TE", "FLEX", "BN"], roster=roster,
        rostered=frozenset(roster), players=players, budget_left=None, projections_at=None,
        trending=Trending({p: 100 - n for n, p in enumerate(free)}, None),
    )  # fmt: skip
    for trend in advice.trending:
        if trend.worth_claim:
            assert advice.moves
            assert max(m.gain for m in advice.moves) >= trend.gain - 1e-9


def test_an_espn_free_agent_on_a_bye_is_offered_from_next_week() -> None:
    mine = [(1, 20), (2, 14), (3, 2)]
    snapshot = EspnWaiverSnapshot.model_validate(
        {
            "season": 2027,
            "period": 4,
            "teamId": 1,
            "lineupSlotCounts": {"2": 2, "20": 1},
            "teams": [{"id": 1, "players": [pid for pid, _ in mine]}],
            "players": [
                *(player(pid, points) for pid, points in mine),
                player(9, 0, team=8, status="FREEAGENT") | {"seasonProjected": 306},
            ],
        }
    )
    byes = {"DET": 4}
    [move] = espn_advice(snapshot, datetime(2027, 9, 29, 12, tzinfo=UTC), byes=byes).moves
    assert (move.add.player_id, move.from_next_week) == ("9", True)
    assert evening_line(_move(move, {})).endswith("over the next 4 weeks, from next week).")


def _free(team: str | None, bye: int | None) -> tuple[str, ...]:
    """Who is picked up in week 10: a healthy free back with 0 this week and 18 a game."""
    players = {
        "r1": LivePlayer("r1", "r1", Position.RB, "KC", None, 2.0, 2.0, bye_week=7),
        "fa": LivePlayer("fa", "fa", Position.RB, team, None, 0.0, 18.0, bye_week=bye),
    }
    advice = advise(
        week=10, roster_positions=["RB"], roster=["r1"], rostered=frozenset(["r1"]),
        players=players, budget_left=None, projections_at=None,
    )  # fmt: skip
    return tuple(m.add.player_id for m in advice.moves)


def test_only_a_player_whose_team_is_off_is_offered_with_nothing_this_week() -> None:
    assert _free("DET", 10) == ("fa",)  # his bye, by the schedule
    assert _free("DET", None) == ("fa",)  # no schedule: nobody on his team scores
    assert _free("DET", 7) == ()  # his team plays: he just isn't expected to
    assert _free("KC", None) == ()  # no schedule, and a teammate is expected to score
    assert _free(None, None) == ()  # no team at all


def test_a_player_with_no_later_week_is_not_added() -> None:
    players = {
        "r1": LivePlayer("r1", "r1", Position.RB, "KC", None, 2.0, 2.0),
        "fa": LivePlayer("fa", "fa", Position.RB, "DET", None, 0.0, 18.0),
    }
    advice = advise(
        week=17, roster_positions=["RB"], roster=["r1"], rostered=frozenset(["r1"]),
        players=players, budget_left=None, projections_at=None, season_end=17,
    )  # fmt: skip
    assert advice.moves == ()
