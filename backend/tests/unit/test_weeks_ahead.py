"""Weeks ahead (issue #1978): byes, open spots and the best lineup of every later week, from
a made-up roster, and the two routes on a made-up Sleeper league and ESPN league."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.main import create_app
from ontheclock.waivers.guillotine_bids import lineup_total
from ontheclock.waivers.live import LivePlayer
from ontheclock.waivers.replay import SeatView
from ontheclock.waivers.swap import Context
from ontheclock.waivers.weeks_ahead import WeeksAhead, weeks_ahead
from tests.conftest import FakeSleeperAPI
from tests.swap_helpers import ROUTE, install
from tests.unit.test_api_swap_espn import WAIVERS as ESPN_WAIVERS
from tests.unit.test_api_swap_espn import _body as espn_body

ESPN_AHEAD = "/api/v1/espn/leagues/42/weeks-ahead"
QB, RB, WR, TE, K = Position.QB, Position.RB, Position.WR, Position.TE, Position.K
S = RosterSlot


class _Usual:
    """Each player's usual game; 0 on his bye or when ruled out."""

    def __init__(self, players: dict[str, LivePlayer], out: frozenset[str]) -> None:
        self.players, self.out = players, out

    def per_game(self, player_id: str, week: int) -> float:
        return self.players[player_id].per_game

    def expected(self, player_id: str, week: int) -> float:
        return self.outlook(player_id, week, week)

    def outlook(self, player_id: str, week: int, now: int) -> float:
        player = self.players[player_id]
        if player_id in self.out or player.bye_week == week:
            return 0.0
        return player.per_game


def _player(pid: str, position: Position, points: float, bye: int | None = None) -> LivePlayer:
    return LivePlayer(pid, pid.upper(), position, "KC", None, points, points, bye_week=bye)


def _context(
    seats: tuple[RosterSlot, ...],
    *players: LivePlayer,
    weeks: tuple[int, ...] = (8, 9, 10),
    out: frozenset[str] = frozenset(),
    knocked: str | None = None,
    empty: bool = False,
) -> Context:
    by_id = {p.player_id: p for p in players}
    roster = frozenset() if empty else frozenset(by_id)
    view = SeatView(
        week=weeks[0],
        remaining=weeks,
        roster=roster,
        free=frozenset(),
        budget=None,
        roster_cap=len(by_id),
        seats=seats,
        positions={pid: p.position for pid, p in by_id.items() if p.position is not None},
        knowledge=_Usual(by_id, out),
    )
    return Context(view, by_id, roster, frozenset(), {}, {}, None, "", "", out=knocked)


def _open(found: WeeksAhead, week: int) -> list[RosterSlot]:
    return list(next(w for w in found.weeks if w.week == week).open)


def test_a_tight_end_on_a_bye_leaves_his_spot_open_and_the_flex_filled() -> None:
    context = _context(
        (S.QB, S.TE, S.FLEX),
        _player("q", QB, 20),
        _player("t", TE, 9, bye=9),
        _player("r", RB, 10),
        _player("r2", RB, 5),
    )
    found = weeks_ahead(context)
    assert [w.week for w in found.weeks] == [9, 10]
    nine = found.weeks[0]
    assert _open(found, 9) == [S.TE]
    assert [p.player_id for p in nine.byes] == ["t"]
    assert [(s.slot, s.player.player_id) for s in nine.lineup] == [(S.QB, "q"), (S.FLEX, "r")]
    assert _open(found, 10) == []
    assert found.byes_known


def test_superflex_and_two_overlapping_flexes_open_only_what_nobody_can_fill() -> None:
    context = _context(
        (S.QB, S.SUPER_FLEX, S.WRRB_FLEX, S.REC_FLEX),
        _player("q", QB, 20, bye=9),
        _player("w", WR, 12),
        _player("r", RB, 10),
        _player("t", TE, 8),
    )
    found = weeks_ahead(context)
    assert _open(found, 9) == [S.QB]
    assert _open(found, 10) == []


def test_a_player_ruled_out_leaves_his_spot_open() -> None:
    context = _context((S.K,), _player("k", K, 8), out=frozenset({"k"}))
    assert [_open(weeks_ahead(context), w) for w in (9, 10)] == [[S.K], [S.K]]


def test_an_unknown_schedule_is_said_to_be_unknown() -> None:
    found = weeks_ahead(_context((S.QB,), _player("q", QB, 20)))
    assert not found.byes_known
    assert all(w.byes == () for w in found.weeks)


def test_one_week_left_and_none_left() -> None:
    one = weeks_ahead(_context((S.QB,), _player("q", QB, 20), weeks=(16, 17)))
    assert [w.week for w in one.weeks] == [17]
    assert weeks_ahead(_context((S.QB,), _player("q", QB, 20), weeks=(17,))).weeks == ()


def test_a_team_knocked_out_or_without_players_has_no_weeks() -> None:
    player = _player("q", QB, 20)
    knocked = weeks_ahead(_context((S.QB,), player, knocked="You're out."))
    assert (knocked.weeks, knocked.out) == ((), "You're out.")
    assert weeks_ahead(_context((S.QB,), player, empty=True)).weeks == ()


def test_a_slot_nobody_in_the_numbers_could_fill_is_left_out() -> None:
    found = weeks_ahead(_context((S.QB, S.LB), _player("q", QB, 20)))
    assert _open(found, 9) == []
    assert found.unrated


def test_only_a_defender_spot_left_out_is_said() -> None:
    assert not weeks_ahead(_context((S.QB, S.K), _player("q", QB, 20))).unrated


def test_a_weeks_points_are_its_lineups_and_the_bids_own_total() -> None:
    context = _context(
        (S.QB, S.RB, S.FLEX),
        _player("q", QB, 20.3),
        _player("r", RB, 11.1, bye=9),
        _player("w", WR, 7.7),
        _player("r2", RB, 6.4),
    )
    for week in weeks_ahead(context).weeks:
        assert week.points == sum(s.points for s in week.lineup)
        total = lineup_total(context.view, sorted(context.view.roster), week.week)
        assert abs(week.points - total) < 1e-9


# ------------------------------------------------------------------------ the routes


def _app(**settings: Any) -> TestClient:
    given = {"environment": "test", "api_requests_per_minute": 100_000, **settings}
    return TestClient(create_app(Settings(**given)))


def _shape(body: dict[str, Any]) -> None:
    assert body["weeks"], body
    assert all(w["week"] > body["week"] for w in body["weeks"])
    for week in body["weeks"]:
        assert week["points"] == round(sum(s["points"] for s in week["lineup"]), 1)
        assert all(s["player"]["playerId"] and s["slot"] for s in week["lineup"])


def test_a_sleeper_league(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    with _app() as api:
        response = api.get(f"{ROUTE}/weeks-ahead", params={"user": "me_user"})
        assert response.status_code == 200, response.text
    body = response.json()
    _shape(body)
    assert body["out"] is None
    assert body["projectionsAt"] is not None


def test_a_sleeper_league_that_is_not_there_is_a_404(fake_sleeper: FakeSleeperAPI) -> None:
    install(fake_sleeper)
    with _app() as api:
        response = api.get("/api/v1/sleeper/leagues/999/weeks-ahead", params={"user": "me_user"})
    assert response.status_code == 404


def test_signed_out_is_a_401() -> None:
    with _app(api_token=SecretStr("secret-token-0123456789")) as api:
        for path in (f"{ROUTE}/weeks-ahead?user=me_user", ESPN_AHEAD):
            assert api.get(path).status_code == 401


def test_an_espn_league_read_and_not_read() -> None:
    with _app() as api:
        assert api.get(ESPN_AHEAD).status_code == 404
        assert api.post(ESPN_WAIVERS, json=espn_body()).status_code == 200
        response = api.get(ESPN_AHEAD)
        assert response.status_code == 200, response.text
    _shape(response.json())
