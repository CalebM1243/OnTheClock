"""The defense stream: the frozen formula, the schedule file and the pick."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.waivers import matchup
from ontheclock.waivers.matchup import (
    Candidate,
    Game,
    GameLines,
    Pick,
    WeekLines,
    defense_points,
    parse_week,
    picks,
)
from ontheclock.waivers.resting import RestWatch

NFLVERSE_TEAMS = [
    "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE",
    "DAL", "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC",
    "LA", "LAC", "LV", "MIA", "MIN", "NE", "NO", "NYG",
    "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WAS",
]  # fmt: skip
"""The 32 codes as nflverse writes them (the Rams are ``LA``)."""
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=UTC)
SUNDAY = datetime(2026, 12, 27, 18, 0, tzinfo=UTC)


def test_a_favourite_at_home() -> None:
    # Opponent's implied points 45/2 - 7/2 = 19; own 26.
    assert defense_points(7, 45, True) == pytest.approx(16.268 - 6.859 + 0.56 - 0.304)
    assert defense_points(7, 45, True) == pytest.approx(9.665)


def test_an_underdog_away() -> None:
    assert defense_points(-7, 45, False) == pytest.approx(16.268 - 9.386 - 0.56)


def _row(
    away: str, home: str, spread: str = "3", total: str = "44", **extra: str
) -> dict[str, str]:
    return {"season": "2026", "week": "16", "gameday": "2026-12-27", "gametime": "13:00",
            "away_team": away, "home_team": home, "spread_line": spread, "total_line": total,
            **extra}  # fmt: skip


def _week_rows() -> list[dict[str, str]]:
    return [_row(NFLVERSE_TEAMS[i], NFLVERSE_TEAMS[i + 1]) for i in range(0, 32, 2)]


def test_every_nflverse_team_code_is_one_of_ours() -> None:
    games = parse_week(_week_rows(), 2026, 16)
    assert set(games) == NFL_TEAMS
    assert len(games) == 32


def test_spread_line_is_positive_when_the_home_team_is_favoured() -> None:
    rows = [_row("ARI", "ATL", spread="6.5"), *_week_rows()[1:]]
    games = parse_week(rows, 2026, 16)
    assert (games["ATL"].spread, games["ATL"].home) == (6.5, True)
    assert (games["ARI"].spread, games["ARI"].home) == (-6.5, False)
    assert games["ATL"].kickoff == SUNDAY  # 13:00 US Eastern


@pytest.mark.parametrize(("spread", "total"), [("", "44"), ("3", ""), ("nan", "44"), ("x", "44")])
def test_a_missing_line_gives_no_number(spread: str, total: str) -> None:
    rows = [_row("ARI", "ATL", spread=spread, total=total), *_week_rows()[1:]]
    week = WeekLines(parse_week(rows, 2026, 16), NOW)
    assert week.points("ATL") is None
    assert week.points("ARI") is None
    assert week.points("BAL") is not None


def test_a_team_with_no_game_is_on_bye_and_scores_nothing() -> None:
    week = WeekLines(parse_week(_week_rows()[1:], 2026, 16), NOW)
    assert week.points("ARI") == 0.0
    assert week.points(None) == 0.0


def test_a_week_that_is_not_all_there_is_not_read() -> None:
    assert parse_week(_week_rows()[:12], 2026, 16) == {}
    assert parse_week(_week_rows(), 2026, 17) == {}
    assert parse_week(_week_rows(), 2025, 16) == {}
    broken = [_row("???", "", gameday="soon"), *_week_rows()[1:]]
    assert parse_week(broken, 2026, 16) == {}


def test_a_game_without_a_time_counts_from_the_start_of_its_day() -> None:
    rows = [_row("ARI", "ATL", gametime=""), *_week_rows()[1:]]
    assert parse_week(rows, 2026, 16)["ATL"].kickoff == datetime(2026, 12, 27, 5, 0, tzinfo=UTC)


# --------------------------------------------------------------------------- picks


def _lines(**spreads: float | None) -> WeekLines:
    """Home teams with a 44-point total, kicking off on Sunday."""
    games = {team: Game(s, 44.0, True, SUNDAY) for team, s in spreads.items()}
    return WeekLines(games, NOW)


def _def(team: str) -> Candidate:
    return Candidate(team, team)


LINES = _lines(KC=10, BUF=0, ARI=-10, DEN=-9, NYG=None)


def _pick(
    mine: list[Candidate],
    free: list[Candidate],
    *,
    spots: int = 1,
    now: datetime = NOW,
    lines: WeekLines = LINES,
) -> list[Pick]:
    return picks(lines, spots, mine, free, now)


def test_the_best_free_one_replaces_a_worse_one() -> None:
    [swap] = _pick([_def("ARI")], [_def("BUF"), _def("KC")])
    assert (swap.add, swap.current, swap.drop) == ("KC", "ARI", "ARI")
    assert swap.add_points == pytest.approx(defense_points(10, 44, True))
    assert swap.current_points == pytest.approx(defense_points(-10, 44, True))


def test_less_than_a_point_better_is_not_worth_it() -> None:
    assert defense_points(-9, 44, True) - defense_points(-10, 44, True) < 1
    assert _pick([_def("ARI")], [_def("DEN")]) == []


def test_a_defense_on_bye_is_replaced_and_never_offered() -> None:
    [swap] = _pick([_def("LAR")], [_def("ARI")])
    assert (swap.add, swap.current_points) == ("ARI", 0.0)
    assert _pick([_def("ARI")], [_def("LAR")]) == []


def test_started_games_lock_both_sides() -> None:
    late = SUNDAY + timedelta(minutes=1)
    assert _pick([_def("ARI")], [_def("KC")], now=late) == []
    lines = WeekLines(
        {"ARI": Game(-10, 44, True, SUNDAY + timedelta(days=1)), "KC": Game(10, 44, True, SUNDAY)},
        NOW,
    )
    assert _pick([_def("ARI")], [_def("KC")], now=late, lines=lines) == []  # KC has started
    other = WeekLines(
        {"ARI": Game(-10, 44, True, SUNDAY), "KC": Game(10, 44, True, SUNDAY + timedelta(days=1))},
        NOW,
    )
    assert _pick([_def("ARI")], [_def("KC")], now=late, lines=other) == []  # ARI is locked


def test_no_line_means_no_guess() -> None:
    assert _pick([_def("NYG")], [_def("KC")]) == []
    assert _pick([_def("ARI")], [_def("NYG")]) == []


def test_an_empty_spot_and_a_lineup_without_one() -> None:
    [swap] = _pick([], [_def("KC")])
    assert (swap.current, swap.drop, swap.current_points) == (None, None, 0.0)
    assert _pick([], [_def("KC")], spots=0) == []


def test_a_spare_is_dropped_before_the_starter() -> None:
    [swap] = _pick([_def("ARI"), _def("BUF")], [_def("KC")])
    assert (swap.current, swap.drop) == ("BUF", "ARI")


def test_two_spots_take_the_two_best_and_the_weakest_goes_first() -> None:
    swaps = _pick([_def("ARI"), _def("DEN")], [_def("KC"), _def("BUF")], spots=2)
    assert [(s.current, s.add) for s in swaps] == [("ARI", "KC"), ("DEN", "BUF")]


def test_the_fewest_games_a_week_has() -> None:
    assert len(parse_week(_week_rows()[: matchup.MIN_GAMES], 2026, 16)) == 26


def test_a_swap_worth_exactly_the_edge_is_made(monkeypatch: pytest.MonkeyPatch) -> None:
    edge = defense_points(-9, 44, True) - defense_points(-10, 44, True)
    monkeypatch.setattr(matchup, "MIN_EDGE", edge)
    [swap] = _pick([_def("ARI")], [_def("DEN")])
    assert swap.add == "DEN"


def test_a_spare_whose_game_has_started_is_not_dropped() -> None:
    later = SUNDAY + timedelta(days=1)
    lines = WeekLines(
        {
            "BUF": Game(0, 44, True, later),
            "ARI": Game(-10, 44, True, SUNDAY),
            "KC": Game(10, 44, True, later),
        },
        NOW,
    )
    [swap] = _pick([_def("BUF"), _def("ARI")], [_def("KC")], now=SUNDAY, lines=lines)
    assert (swap.current, swap.drop) == ("BUF", "BUF")


def test_a_defense_without_a_line_is_not_the_starter() -> None:
    [swap] = _pick([_def("NYG"), _def("ARI")], [_def("KC")])
    assert (swap.current, swap.drop) == ("ARI", "NYG")


def test_a_game_has_started_at_kickoff() -> None:
    assert LINES.started("KC", SUNDAY)
    assert not LINES.started("KC", SUNDAY - timedelta(seconds=1))


# -------------------------------------------------------------------------- source

_HEADER = "season,week,gameday,gametime,away_team,home_team,spread_line,total_line\n"


def _csv() -> str:
    lines = [",".join(r[k] for k in _HEADER.strip().split(",")) for r in _week_rows()]
    return _HEADER + "\n".join(lines) + "\n"


class Source:
    """The schedule file behind a mock transport, with hand-moved clocks."""

    def __init__(self, timeout: float = 5.0) -> None:
        self.calls = 0
        self.seconds = 0.0
        self.now = NOW
        self.answer: Callable[[], Awaitable[httpx.Response]] = self.good
        self.modified = NOW - timedelta(hours=2)
        self.lines = GameLines(
            client=httpx.AsyncClient(transport=httpx.MockTransport(self._handle)),
            monotonic=lambda: self.seconds,
            clock=lambda: self.now,
            timeout=timeout,
        )

    async def _handle(self, request: httpx.Request) -> httpx.Response:
        assert str(request.url) == matchup.SOURCE_URL
        self.calls += 1
        return await self.answer()

    async def good(self) -> httpx.Response:
        headers = {"last-modified": format_datetime(self.modified, usegmt=True)}
        return httpx.Response(200, text=_csv(), headers=headers)

    async def down(self) -> httpx.Response:
        return httpx.Response(503)

    def week(self) -> WeekLines | None:
        return asyncio.run(self.lines.week(2026, 16))


def test_the_file_is_read_once_and_kept_a_few_hours() -> None:
    source = Source()
    first = source.week()
    assert first is not None
    assert first.read_at == NOW
    assert len(first.games) == 32
    source.seconds = matchup.TTL_SECONDS - 1
    source.week()
    assert source.calls == 1
    source.seconds = matchup.TTL_SECONDS
    source.week()
    assert source.calls == 2


def test_a_failed_re_read_shows_the_kept_copy_until_it_is_stale() -> None:
    source = Source()
    source.week()
    source.answer = source.down
    source.seconds = matchup.TTL_SECONDS
    kept = source.week()
    assert kept is not None
    assert kept.read_at == NOW
    assert source.calls == 2
    source.seconds += matchup.RETRY_SECONDS - 1
    assert source.week() is not None
    assert source.calls == 2  # not asked again so soon
    source.seconds = matchup.STALE_SECONDS
    old = source.week()  # the games stay (kickoffs), the lines don't (12 hours)
    assert old is not None
    assert old.points("ATL") is None
    assert old.started("ATL", SUNDAY + timedelta(minutes=1))
    source.seconds = matchup.KEEP_SECONDS
    assert source.week() is None


def test_a_file_the_source_stopped_updating_is_stale() -> None:
    source = Source()
    source.modified = NOW - matchup.MAX_FILE_AGE - timedelta(seconds=1)
    assert source.week() is None


def test_a_slow_source_times_out() -> None:
    source = Source(timeout=0.05)

    async def slow() -> httpx.Response:
        await asyncio.sleep(5)
        return await source.good()

    source.answer = slow
    assert source.week() is None
    source.answer = source.good
    source.seconds = matchup.RETRY_SECONDS
    assert source.week() is not None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(200, text="a,b\n1,2\n"),
        httpx.Response(200, content=b"\xff\xfe\x00"),
    ],
    ids=["missing", "wrong-columns", "not-text"],
)
def test_a_bad_file_means_no_lines(response: httpx.Response) -> None:
    source = Source()

    async def bad() -> httpx.Response:
        return response

    source.answer = bad
    assert source.week() is None


def test_a_file_over_the_size_cap_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(matchup, "MAX_BYTES", 10)
    assert Source().week() is None


def test_the_same_read_feeds_the_week_18_settled_seeds() -> None:
    asked: list[tuple[int, str, str]] = []

    def compute(rows: Sequence[Mapping[str, str]], season: int) -> None:
        asked.append((season, rows[0]["result"], rows[0]["game_type"]))

    source = Source()
    source.lines._resting = RestWatch(compute=compute, start=lambda work: work())
    assert asyncio.run(source.lines.settled_clubs(2026)) is None
    assert asked == [(2026, "", "REG")]  # the test file has neither column
    assert source.calls == 1


def test_no_settled_seeds_from_a_file_that_cannot_be_had() -> None:
    source = Source()
    source.answer = source.down
    assert asyncio.run(source.lines.settled_clubs(2026)) is None


def test_a_locked_defense_is_neither_dropped_nor_replaced() -> None:
    mine = [_def("ARI"), _def("DEN")]
    free = [_def("KC")]
    [swap] = picks(LINES, 1, mine, free, NOW)
    assert swap.drop == "ARI"  # the spare
    [swap] = picks(LINES, 1, mine, free, NOW, frozen={"ARI"})
    assert swap.drop == swap.current == "DEN"  # the spare is locked: the starter goes
    assert picks(LINES, 1, mine, free, NOW, frozen={"DEN"}) == []
