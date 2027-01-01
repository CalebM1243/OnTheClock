"""What defenses give up: the sums, on small made-up seasons."""

from __future__ import annotations

from ontheclock.domain.enums import Position
from ontheclock.waivers.allowed import POSITIONS, Allowed, allowed
from ontheclock.waivers.stats import SeasonStats


def _stats(
    points: list[dict[str, float]],
    teams: dict[str, tuple[tuple[int, str], ...]],
    positions: dict[str, Position],
) -> SeasonStats:
    return SeasonStats(
        points=tuple(points),
        positions=positions,
        teams_playing=tuple(frozenset() for _ in points),
        teams_seen=teams,
        preseason={},
    )


def _row(table: dict[Position, list[Allowed]], position: Position, team: str) -> Allowed:
    return next(r for r in table[position] if r.team == team)


GAMES = {
    1: {"KC": "BUF", "BUF": "KC", "SF": "SEA", "SEA": "SF"},
    2: {"KC": "SF", "SF": "KC"},  # BUF and SEA are off
}
STATS = _stats(
    [{"a": 10.0, "b": 4.0, "c": 7.0, "d": 3.0}, {"a": 20.0, "c": 2.0}],
    {
        "a": ((0, "KC"),),
        "b": ((0, "BUF"),),
        "c": ((0, "SF"),),
        "d": ((0, "XXX"),),
    },
    {"a": Position.RB, "b": Position.RB, "c": Position.WR, "d": Position.DEF},
)


def test_points_go_to_the_defense_the_club_played() -> None:
    table = allowed(STATS, GAMES)
    assert _row(table, Position.RB, "BUF") == Allowed("BUF", 1, 10.0, 1, 10.0)
    assert _row(table, Position.RB, "KC").per_game == 2.0  # 4 from b, then nothing
    assert _row(table, Position.RB, "SF") == Allowed("SF", 2, 10.0, 1, 10.0)


def test_a_bye_is_not_a_game_and_a_club_with_no_game_is_left_out() -> None:
    table = allowed(STATS, GAMES)
    assert _row(table, Position.WR, "SEA").games == 1
    assert {r.team for r in table[Position.QB]} == {"KC", "BUF", "SF", "SEA"}


def test_ranks_run_from_most_to_least_and_ties_share() -> None:
    rows = allowed(STATS, GAMES)[Position.RB]
    assert [(r.place, r.per_game) for r in rows] == sorted((r.place, r.per_game) for r in rows)
    assert [r.place for r in allowed(STATS, GAMES)[Position.K]] == [1, 1, 1, 1]


def test_a_traded_player_counts_for_the_club_he_played_for_that_week() -> None:
    traded = _stats([{"a": 8.0}, {"a": 6.0}], {"a": ((0, "KC"), (2, "BUF"))}, {"a": Position.TE})
    games = {1: {"KC": "SF", "SF": "KC"}, 2: {"BUF": "SEA", "SEA": "BUF"}}
    table = allowed(traded, games)
    assert _row(table, Position.TE, "SF").per_game == 8.0
    assert _row(table, Position.TE, "SEA").per_game == 6.0


def test_the_last_four_games_are_the_recent_ones() -> None:
    season = _stats([{"a": float(n)} for n in range(1, 7)], {"a": ((0, "KC"),)}, {"a": Position.QB})
    games = {week: {"KC": "BUF", "BUF": "KC"} for week in range(1, 7)}
    found = _row(allowed(season, games), Position.QB, "BUF")
    assert (found.games, found.per_game, found.recent) == (6, 3.5, 4.5)


def test_the_points_given_up_add_up_to_the_points_scored() -> None:
    table = allowed(STATS, GAMES)
    for position in POSITIONS:
        given = sum(r.per_game * r.games for r in table[position])
        scored = sum(
            points
            for week in GAMES
            for player, points in STATS.shown_points(week).items()
            if STATS.positions[player] is position
        )
        assert given == scored


def test_another_scoring_gives_other_numbers() -> None:
    doubled = _stats(
        [{k: v * 2 for k, v in week.items()} for week in STATS.points],
        dict(STATS.teams_seen),
        dict(STATS.positions),
    )
    assert _row(allowed(doubled, GAMES), Position.RB, "BUF").per_game == 20.0
