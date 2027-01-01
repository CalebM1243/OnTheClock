"""How teams were built (issue #2206), worked by hand."""

from __future__ import annotations

from dataclasses import replace

from ontheclock.domain.enums import Position
from ontheclock.transactions.built import BuiltCard, built_of
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from tests.conftest import FakeSleeperAPI
from tests.unit.test_api_transactions import ROUTE, _api, _history, league

__all__ = ["league"]

POSITIONS = {"a": Position.RB, "b": Position.WR, "c": Position.TE, "k": Position.K}


def data(*weeks: dict[int, tuple[str, ...]]) -> SeasonData:
    """Each week: team -> the players it started; every one scores 10."""
    rosters = {w: {t: frozenset(p) for t, p in teams.items()} for w, teams in enumerate(weeks, 1)}
    points = {
        w: {p: 10.0 for players in teams.values() for p in players} for w, teams in rosters.items()
    }
    return SeasonData((), POSITIONS, rosters, points, {}, rosters)


def pick(team: int, player: str, *, keeper: bool = False) -> DraftPick:
    return DraftPick(pick_no=1, round=1, team=team, player=player, keeper=keeper)


def got(kind: MoveKind, week: int, team: int, player: str) -> Move:
    return Move(kind, week, (Side(team, frozenset([player]), frozenset()),))


def let_go(week: int, team: int, player: str) -> Move:
    return Move(MoveKind.FREE_AGENT, week, (Side(team, frozenset(), frozenset([player])),))


def built(
    season: SeasonData,
    moves: list[Move],
    draft: list[DraftPick],
    *,
    last_week: int = 14,
    dynasty: bool = False,
) -> BuiltCard:
    card = built_of(
        season,
        moves,
        draft,
        last_week=last_week,
        dynasty=dynasty,
        names={"a": "Ann Alpha"},
        about=lambda _p: ("RB", "KC"),
    )
    assert card is not None
    return card


def weeks_of(card: BuiltCard, team: int = 1) -> list[dict[str, float]]:
    found = next(t for t in card.teams if t.team == team)
    return [dict(points) for _, points in found.all.by_week]


def test_dropped_and_picked_up_again_is_a_pickup() -> None:
    season = data({1: ("a",)}, {1: ()}, {1: ("a",)}, {1: ("a",)})
    moves = [let_go(1, 1, "a"), got(MoveKind.WAIVER, 2, 1, "a")]
    card = built(season, moves, [pick(1, "a")])
    assert weeks_of(card) == [{"drafted": 10}, {}, {"added": 10}, {"added": 10}]


def test_traded_away_and_back_is_traded_for() -> None:
    season = data({1: ("a",)}, {2: ("a",)}, {1: ("a",)})
    moves = [
        Move(
            MoveKind.TRADE,
            2,
            (Side(1, frozenset(), frozenset("a")), Side(2, frozenset("a"), frozenset())),
        ),
        Move(
            MoveKind.TRADE,
            3,
            (Side(1, frozenset("a"), frozenset()), Side(2, frozenset(), frozenset("a"))),
        ),
    ]
    card = built(season, moves, [pick(1, "a")])
    assert weeks_of(card) == [{"drafted": 10}, {}, {"traded": 10}]
    assert weeks_of(card, 2) == [{}, {"traded": 10}, {}]


def test_kept_other_and_dynasty() -> None:
    season = data({1: ("a", "b")})
    card = built(season, [], [pick(1, "a", keeper=True)])
    assert dict(card.teams[0].all.points) == {"kept": 10, "other": 10}
    dynasty = built(season, [], [pick(1, "a")], dynasty=True)
    assert dict(dynasty.teams[0].all.points) == {"drafted": 10, "before": 10}
    # A drafted player another team ends up with, with no move that says how.
    moved = built(data({2: ("a",)}), [], [pick(1, "a")])
    assert dict(moved.teams[0].all.points) == {"other": 10}
    # Let go, then back without a move.
    back = built(data({1: ("a",)}, {1: ()}, {1: ("a",)}), [let_go(1, 1, "a")], [pick(1, "a")])
    assert weeks_of(back) == [{"drafted": 10}, {}, {"other": 10}]


def test_kickers_can_be_left_out_and_playoffs_do_not_count() -> None:
    season = data({1: ("a", "k")}, {1: ("a", "k")}, {1: ("a", "k")})
    card = built(season, [got(MoveKind.FREE_AGENT, 1, 1, "k")], [pick(1, "a")], last_week=2)
    team = card.teams[0]
    assert card.weeks == (1, 2)
    assert dict(team.all.points) == {"drafted": 20, "added": 20}
    assert dict(team.skill.points) == {"drafted": 20}
    best = team.all.best["drafted"][0]
    assert (best.name, best.points) == ("Ann Alpha", 20)


def test_a_week_with_nothing_is_named_and_no_lineups_is_no_card() -> None:
    season = data({1: ("a",)}, {}, {1: ("a",)})
    assert built(season, [], [pick(1, "a")]).missing_weeks == (2,)
    assert built_of(data(), [], [], last_week=14, dynasty=False, names={}, about=str.split) is None  # type: ignore[arg-type]


def test_the_sleeper_and_espn_routes(league: FakeSleeperAPI) -> None:
    league.responses["/user/bob"] = {"user_id": "2", "username": "bob"}
    with _api() as api:
        got_back = api.get(ROUTE.replace("transactions", "built"), params={"user": "bob"})
        assert got_back.status_code == 200, got_back.text
        body = got_back.json()
        assert (body["myTeam"], body["weeks"]) == (2, [1, 2, 3])
        # Team 2 started the star in week 1, then the three it traded him for.
        assert [t["team"] for t in body["teams"]] == [1, 2]
        assert body["teams"][1]["all"]["points"]["traded"] > 0

        espn = "/api/v1/espn/leagues/555"
        assert api.get(f"{espn}/built").status_code == 404
        assert api.post(f"{espn}/transactions", json=_history()).status_code == 200
        kept = api.get(f"{espn}/built").json()
    # Week 2 starts 20 + 3 for team 1: 20 came in the trade.
    assert kept["teams"][0]["all"]["byWeek"][1]["points"]["traded"] == 20


def test_a_league_that_began_late_misses_no_week() -> None:
    season = data({}, {}, {1: ("a",)}, {1: ("a",)})
    late = replace(season, rosters={w: season.rosters[w] for w in (3, 4)})
    card = built_of(
        late,
        [],
        [pick(1, "a")],
        last_week=14,
        dynasty=False,
        names={},
        about=lambda _p: ("RB", "KC"),
        first_week=3,
    )
    assert card is not None
    assert card.weeks == (3, 4)
    assert card.missing_weeks == ()
