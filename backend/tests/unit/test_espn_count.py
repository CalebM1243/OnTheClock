"""An ESPN league's scores between two reads of ESPN, counted from the week's live stats
in the league's own scoring. Made-up reads and stats only."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ontheclock.config import Settings
from ontheclock.lineups.espn import espn_week
from ontheclock.lineups.espn_count import (
    FRESH,
    POINTS_BANDS,
    YARDS_BANDS,
    Check,
    Checks,
    Pay,
    check,
    counted_week,
    league_pay,
    matched_ids,
    paying_rules,
    row_points,
    running_count,
)
from ontheclock.lineups.game_clock import GameClock
from ontheclock.lineups.league import LineupWeek
from ontheclock.lineups.live import OVER
from ontheclock.lineups.stat_lines import StatLines, parse_rows
from ontheclock.main import create_app
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.matchup import Game, WeekLines
from tests.unit.test_game_clock import ON
from tests.unit.test_lineup_api import AT, _api, _espn
from tests.unit.test_lineup_live import _Lines
from tests.unit.test_waiver_espn import LEAGUE as ESPN_LEAGUE

if TYPE_CHECKING:
    from ontheclock.adapters.espn.players import SleeperIndex

READ = AT
"""When ESPN was read."""
KICKOFF = READ + timedelta(minutes=30)
NOW = KICKOFF + timedelta(hours=1)
DEFENSE = -16012  # Kansas City's defense, on the made-up roster

RULES: list[dict[str, Any]] = [
    {"statId": 3, "points": 0.04},
    {"statId": 4, "points": 4},
    {"statId": 20, "points": -2},
    {"statId": 24, "points": 0.1},
    {"statId": 25, "points": 6},
    {"statId": 42, "points": 0.1},
    {"statId": 43, "points": 6},
    {"statId": 53, "points": 1},
    {"statId": 72, "points": -2},
    {"statId": 99, "points": 0, "pointsOverrides": {"16": 1}},
    {"statId": 95, "points": 0, "pointsOverrides": {"16": 2}},
    {"statId": 89, "points": 0, "pointsOverrides": {"16": 5}},
    {"statId": 90, "points": 0, "pointsOverrides": {"16": 4}},
    {"statId": 91, "points": 0, "pointsOverrides": {"16": 3}},
    {"statId": 92, "points": 0, "pointsOverrides": {"16": 1}},
    {"statId": 123, "points": 0, "pointsOverrides": {"16": -1}},
    {"statId": 124, "points": 0, "pointsOverrides": {"16": -3}},
    {"statId": 125, "points": 0, "pointsOverrides": {"16": -5}},
    {"statId": 128, "points": 0, "pointsOverrides": {"16": 5}},
    {"statId": 129, "points": 0, "pointsOverrides": {"16": 3}},
    {"statId": 133, "points": 0, "pointsOverrides": {"16": -3}},
]


def _raw(rules: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    raw = _espn(actuals=True, **extra)
    raw["scoringItems"] = RULES if rules is None else rules
    return raw


def _snapshot(rules: list[dict[str, Any]] | None = None, **extra: Any) -> EspnWaiverSnapshot:
    return EspnWaiverSnapshot.model_validate(_raw(rules, **extra))


def _pay(rules: list[dict[str, Any]] | None = None) -> Pay:
    pay = league_pay(_snapshot(rules))
    assert pay is not None
    return pay


class _Index:
    """Sleeper's players: ESPN player 1 is Sleeper's "s1", and so on; ``unknown`` have no
    sure match."""

    def __init__(self, unknown: frozenset[int] = frozenset()) -> None:
        self._unknown = unknown

    def by_espn_id(self, espn_id: int) -> Any:
        if espn_id in self._unknown:
            return None
        return SimpleNamespace(player_id=f"s{espn_id}")

    def by_name(self, name: str, position: object, team: object) -> Any:
        return None


def _games(kickoff: datetime = KICKOFF) -> WeekLines:
    return WeekLines({"KC": Game(None, None, True, kickoff)}, READ)


def _row(player_id: str, **stats: float) -> dict[str, Any]:
    return {"player_id": player_id, "stats": stats}


ROWS = parse_rows(
    [
        _row("s1", pass_yd=250, pass_td=2, pass_int=1, rush_yd=12),  # 10 + 8 - 2 + 1.2
        _row("s2", rush_yd=80, rush_td=1, rec=3, rec_yd=20),  # 8 + 6 + 3 + 2
        _row("s11", rec=6, rec_yd=84, rec_td=1, fum_lost=1),  # 6 + 8.4 + 6 - 2
        _row("KC", sack=3, int=1, pts_allow=17, yds_allow=150),  # 3 + 2 + 1 + 3
    ]
)


def _week(snapshot: EspnWaiverSnapshot | None = None) -> LineupWeek:
    return espn_week(snapshot or _snapshot(), READ)


def _count(
    week: LineupWeek | None = None,
    snapshot: EspnWaiverSnapshot | None = None,
    index: Any = None,
    rows: Any = ROWS,
    games: WeekLines | None = None,
    now: datetime = NOW,
) -> Any:
    snapshot = snapshot or _snapshot()
    return running_count(
        week or _week(snapshot),
        snapshot,
        cast("SleeperIndex", _Index() if index is None else index),
        rows,
        _games() if games is None else games,
        now,
    )


# The league's rules


def test_the_rules_pay_by_sleepers_keys_and_the_bands_by_espns_rule() -> None:
    pay = _pay()
    assert pay.table["pass_yd"] == 0.04
    assert pay.table["rec"] == 1.0
    assert pay.table["sack"] == 1.0
    assert not [key for key in pay.table if key.startswith(("pts_allow", "yds_allow"))]
    assert pay.bands[89] == 5.0
    assert pay.bands[125] == -5.0
    assert pay.bands[133] == -3.0


def test_no_rules_no_count() -> None:
    assert league_pay(_snapshot([])) is None
    snapshot = EspnWaiverSnapshot.model_validate(_espn(actuals=True))  # an older extension
    assert league_pay(snapshot) is None


def test_a_rule_that_pays_and_cannot_be_read_means_no_count() -> None:
    unreadable = [*RULES, {"statId": 9999, "points": 2}]
    assert league_pay(_snapshot(unreadable)) is None
    assert _count(snapshot=_snapshot(unreadable)) is None
    # The one-point safety is let through, and the bands are read here.
    assert league_pay(_snapshot([*RULES, {"statId": 209, "points": 1}])) is not None
    band = {"statId": 121, "points": 0, "pointsOverrides": {"16": 0.5}}
    pay = league_pay(_snapshot([*RULES, band]))
    assert pay is not None
    assert pay.bands[121] == 0.5


# One row


@pytest.mark.parametrize(
    ("stats", "points"),
    [
        ({"pass_yd": 250, "pass_td": 2, "pass_int": 1, "rush_yd": 12}, 17.2),
        ({"rec": 6, "rec_yd": 84, "rec_td": 1, "fum_lost": 1}, 18.4),
        ({"off_snp": 31, "pts_ppr": 99}, 0.0),  # nothing the league pays for
        ({}, 0.0),
    ],
)
def test_a_players_row_is_each_stat_times_its_pay(stats: dict[str, float], points: float) -> None:
    assert row_points(_row("x", **stats), _pay(), defense=False) == pytest.approx(points)


def test_no_row_yet_is_nothing_scored() -> None:
    assert row_points(None, _pay(), defense=False) == 0.0


@pytest.mark.parametrize(
    ("allowed", "points"),
    [(0, 5), (1, 4), (6, 4), (7, 3), (13, 3), (14, 1), (17, 1), (18, 0), (21, 0), (22, 0),
     (27, 0), (28, -1), (34, -1), (35, -3), (45, -3), (46, -5), (70, -5)],
)  # fmt: skip
def test_points_allowed_fall_in_espns_bands_not_sleepers(allowed: int, points: float) -> None:
    # 18 to 20 pay nothing on ESPN; Sleeper's 14-20 band would have paid the 14-17 rule.
    row = _row("KC", pts_allow=allowed, yds_allow=250, pts_allow_14_20=1.0)
    assert row_points(row, _pay(), defense=True) == points


@pytest.mark.parametrize(
    ("yards", "points"), [(-3, 5), (0, 5), (99, 5), (100, 3), (199, 3), (200, 0), (400, -3),
                          (449, -3), (450, 0)],
)  # fmt: skip
def test_yards_allowed_fall_in_their_band(yards: int, points: float) -> None:
    row = _row("KC", pts_allow=20, yds_allow=yards)
    assert row_points(row, _pay(), defense=True) == points


def test_a_defense_with_no_row_has_allowed_nothing_as_on_espn_at_kickoff() -> None:
    assert row_points(None, _pay(), defense=True) == 10.0
    assert row_points(_row("KC", sack=2), _pay(), defense=True) == 12.0


def test_the_bands_cover_every_whole_number_once() -> None:
    for bands in (POINTS_BANDS, YARDS_BANDS):
        for amount in range(0, 700):
            hits = [
                rule
                for rule, low, high in bands
                if (low is None or amount >= low) and (high is None or amount <= high)
            ]
            assert len(hits) == 1, (amount, hits)


@pytest.mark.parametrize(
    "row",
    [
        {"player_id": "x"},
        {"player_id": "x", "stats": "none"},
        {"player_id": "x", "stats": {"rec": "six"}},
        {"player_id": "x", "stats": {"rec": True}},
        {"player_id": "x", "stats": {"rec": float("nan")}},
        {"player_id": "x", "stats": {"rec": float("inf")}},
    ],
)
def test_a_row_that_cannot_be_read_is_not_guessed(row: dict[str, Any]) -> None:
    assert row_points(row, _pay(), defense=False) is None


# Matching


def test_a_defense_is_its_club_and_a_player_his_sure_match() -> None:
    snapshot = _snapshot()
    players = {str(p.id): p for p in snapshot.players}
    ids = matched_ids(players, _Index(frozenset({2})))  # type: ignore[arg-type]
    assert ids["1"] == "s1"
    assert "2" not in ids
    assert ids[str(DEFENSE)] == "KC"
    # Without Sleeper's player list only defenses can be matched.
    assert set(matched_ids(players, None)) == {str(DEFENSE)}


# The count


def test_the_count_covers_both_teams_players_whose_game_is_on() -> None:
    count = _count()
    assert count is not None
    assert count.points["1"] == pytest.approx(17.2)  # my starter
    assert count.points["2"] == pytest.approx(19.0)  # on my bench
    assert count.points["11"] == pytest.approx(18.4)  # their starter
    assert count.points["3"] == 0.0  # no row yet
    assert count.since == READ
    assert count.sleeper_ids["1"] == "s1"


def test_the_week_takes_the_count_as_scores_read_just_now() -> None:
    week = _week()
    count = _count(week)
    after = counted_week(week, count)
    assert after.scored is not None
    assert after.scored["1"] == pytest.approx(17.2)
    assert after.scored_at is None
    assert week.scored_at == READ  # the read itself is untouched
    # A player the count doesn't cover keeps the read's number.
    kept = set(week.scored or {}) - set(count.points)
    assert all(after.scored[p] == (week.scored or {})[p] for p in kept)


@pytest.mark.parametrize(
    ("now", "kickoff"),
    [
        (READ + FRESH, READ - timedelta(hours=1)),  # a fresh read is ESPN's own word
        (READ + timedelta(minutes=10), READ + timedelta(hours=3)),  # nothing has kicked off
        (NOW + timedelta(days=1), READ - timedelta(hours=5)),  # over at the read
    ],
)
def test_espns_numbers_stand_when_there_is_nothing_to_count(
    now: datetime, kickoff: datetime
) -> None:
    assert _count(games=_games(kickoff), now=now) is None


def test_a_game_on_at_the_read_is_counted_and_one_over_then_is_not() -> None:
    on_at_read = _count(games=_games(READ - timedelta(hours=1)))
    assert on_at_read is not None
    assert on_at_read.points["1"] == pytest.approx(17.2)


def test_no_count_without_the_schedule_the_stats_or_a_read_time() -> None:
    week = _week()
    snapshot = _snapshot()
    assert running_count(week, snapshot, _Index(), ROWS, None, NOW) is None  # type: ignore[arg-type]
    assert _count(rows={}) is None
    assert _count(week=replace(week, scored_at=None)) is None


def test_a_starter_who_cannot_be_matched_means_no_count_at_all() -> None:
    assert _count(index=_Index(frozenset({1}))) is None  # my starter
    assert _count(index=_Index(frozenset({11}))) is None  # theirs
    # Without Sleeper's player list nobody but a defense can be matched.
    assert running_count(_week(), _snapshot(), None, ROWS, _games(), NOW) is None


def test_a_bench_player_who_cannot_be_matched_keeps_the_reads_number() -> None:
    count = _count(index=_Index(frozenset({2})))
    assert count is not None
    assert "2" not in count.points
    assert count.points["1"] == pytest.approx(17.2)


def test_a_starters_row_that_cannot_be_read_means_no_count() -> None:
    rows = {**ROWS, "s1": {"player_id": "s1", "stats": {"pass_yd": "many"}}}
    assert _count(rows=rows) is None


# The routes


def _stats(rows: list[dict[str, Any]]) -> StatLines:
    async def feed(season: int, week: int) -> object:
        return rows

    return StatLines(feed)


class _News:
    async def player_index(self) -> Any:
        return _Index()


FEED = [
    _row("s1", pass_yd=250, pass_td=2, pass_int=1, rush_yd=12, pass_att=31, pass_cmp=22),
    _row("s11", rec=6, rec_yd=84, rec_td=1, fum_lost=1),
]


@pytest.fixture(autouse=True)
def _sleepers_players(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.api.espn_count.get_espn_news", lambda app: _News())


def _answers(after: timedelta, feed: list[dict[str, Any]] | None = None) -> tuple[Any, Any]:
    """The Lineup answer and Both lineups ``after`` the league was read (the server stamps
    a read with its own clock, so the game is set half an hour after this moment)."""
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    read = datetime.now(UTC)
    games = _games(read + timedelta(minutes=30))

    async def clocks(season: int, week: int) -> object:
        return [{"metadata": {**ON, "away_team": "KC", "home_team": "DEN"}}]

    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.game_lines = _Lines(games, read)
        state.game_clock = GameClock(clocks)
        assert api.post(f"{route}/waivers", content=json.dumps(_raw())).status_code == 200
        state.game_lines = _Lines(games, read + after)
        state.stat_lines = _stats(FEED if feed is None else feed)
        lineup = api.get(f"{route}/lineup")
        both = api.get(f"{route}/lineup/matchup")
    assert lineup.status_code == 200, lineup.text
    assert both.status_code == 200, both.text
    return lineup.json(), both.json()


def _players(body: object) -> list[dict[str, Any]]:
    if isinstance(body, dict):
        here = [body] if "playerId" in body else []
        return here + [p for v in body.values() for p in _players(v)]
    return [p for v in body for p in _players(v)] if isinstance(body, list) else []


def test_the_lineup_shows_our_count_and_says_since_when() -> None:
    before = datetime.now(UTC)
    lineup, both = _answers(timedelta(minutes=90))
    live = lineup["live"]
    assert live["points"] == pytest.approx(17.2)
    assert live["opponentPoints"] == pytest.approx(18.4)
    since = datetime.fromisoformat(live["countedSince"])
    assert before - timedelta(seconds=1) <= since <= datetime.now(UTC)
    # Scores read just now: nothing is said to be missing or old.
    assert (live["unscored"], live["ended"], live["asOf"]) == (False, False, None)
    mine = next(p for p in _players(lineup) if p["playerId"] == "1")
    assert mine["scored"] == pytest.approx(17.2)
    assert mine["line"].startswith("22/31 pass, 250 yds, 2 TD")
    # The real game clock stands beside our count: one starter each, in "Q3 4:12".
    assert (live["minutesLeft"], live["opponentMinutesLeft"]) == (19, 19)
    assert mine["game"]["time"] == "Q3 4:12"
    theirs = next(p for p in _players(both) if p["playerId"] == "11")
    assert theirs["scored"] == pytest.approx(18.4)
    assert theirs["line"].startswith("6 rec, 84 yds, 1 TD")


def test_before_the_kickoff_and_without_stats_the_read_stands() -> None:
    lineup, _ = _answers(timedelta(minutes=25))
    assert "countedSince" not in (lineup.get("live") or {})
    lineup, _ = _answers(timedelta(minutes=90), feed=[])
    assert "countedSince" not in lineup["live"]
    assert lineup["live"]["unscored"] is True  # as before: the read is older than the game
    assert not [p for p in _players(lineup) if "line" in p]


# The check against ESPN's finished games

OVER_AT_READ = READ - timedelta(hours=5)
"""A kickoff whose game was long over when ESPN was read."""
RIGHT = {1: 17.2, 2: 19.0, 3: 0.0, 4: 0.0, 5: 0.0}
"""By ESPN id, what ROWS count for in these rules."""


def _scored(
    actual: dict[int, float], rules: list[dict[str, Any]] | None = None, **extra: Any
) -> EspnWaiverSnapshot:
    raw = _raw(rules, **extra)
    for player in raw["players"]:
        if player["id"] in actual:
            player["actual"] = actual[player["id"]]
    return EspnWaiverSnapshot.model_validate(raw)


def _check(
    snapshot: EspnWaiverSnapshot,
    *,
    kickoff: datetime = OVER_AT_READ,
    now: datetime = NOW,
    rows: Any = ROWS,
    index: Any = None,
) -> Check | None:
    return check(
        _week(snapshot),
        snapshot,
        cast("SleeperIndex", _Index() if index is None else index),
        rows,
        _games(kickoff),
        now,
    )


def test_a_league_whose_finished_players_match_is_not_off() -> None:
    found = _check(_scored(RIGHT))
    assert found == Check(5, 0, 0.0)
    assert found.league_off is False


def test_half_a_point_apart_still_matches() -> None:
    assert _check(_scored({1: 17.7})) == Check(1, 0, 0.5)


@pytest.mark.parametrize(
    ("actual", "compared", "off", "league_off"),
    [
        ({**RIGHT, 5: 3.0}, 5, 1, False),  # one among many: a stat correction
        ({1: 17.2, 2: 19.0, 3: 0.0, 4: 3.0}, 4, 1, True),  # one among few
        ({**RIGHT, 4: 3.0, 5: 3.0}, 5, 2, True),  # two
    ],
)
def test_how_many_off_players_leave_the_count_out(
    actual: dict[int, float], compared: int, off: int, league_off: bool
) -> None:
    found = _check(_scored(actual))
    assert found is not None
    assert (found.compared, found.off, found.league_off) == (compared, off, league_off)


def test_a_player_espn_shows_no_score_for_is_left_out_not_taken_as_nothing() -> None:
    assert _check(_scored({1: 17.2})) == Check(1, 0, 0.0)
    assert _check(_scored({})) is None


def test_a_player_without_a_sure_match_is_left_out() -> None:
    found = _check(_scored({1: 17.2, 2: 99.0}), index=_Index(frozenset({2})))
    assert found == Check(1, 0, 0.0)


def test_a_defense_band_read_wrongly_shows() -> None:
    def with_defense(rules: list[dict[str, Any]]) -> EspnWaiverSnapshot:
        raw = _raw(rules)
        raw["teams"][0]["players"] = [*raw["teams"][0]["players"], DEFENSE]
        next(p for p in raw["players"] if p["id"] == DEFENSE)["actual"] = 9.0
        return EspnWaiverSnapshot.model_validate(raw)

    assert _check(with_defense(RULES)) == Check(1, 0, 0.0)
    wrong = [{**r, "pointsOverrides": {"16": 7}} if r["statId"] == 92 else r for r in RULES]
    found = _check(with_defense(wrong))
    assert found == Check(1, 1, 6.0)
    assert found.league_off


@pytest.mark.parametrize(
    ("kickoff", "now"),
    [
        (READ - timedelta(hours=1), NOW),  # on when ESPN was read
        (READ + timedelta(hours=3), NOW),  # not started
        (READ - OVER - timedelta(minutes=5), READ + timedelta(minutes=10)),  # just over
    ],
)
def test_only_games_over_at_the_read_and_settled_are_compared(
    kickoff: datetime, now: datetime
) -> None:
    assert _check(_scored(RIGHT), kickoff=kickoff, now=now) is None


def test_a_game_over_thirty_minutes_is_compared() -> None:
    kickoff = READ - OVER - timedelta(minutes=5)
    now = kickoff + OVER + timedelta(minutes=30)
    assert _check(_scored(RIGHT), kickoff=kickoff, now=now) == Check(5, 0, 0.0)


def test_no_check_without_the_stats_the_rules_the_scores_or_a_schedule() -> None:
    snapshot = _scored(RIGHT)
    assert _check(snapshot, rows={}) is None
    assert _check(_scored(RIGHT, rules=[])) is None
    assert _check(_scored(RIGHT).model_copy(update={"actuals": False})) is None
    assert check(_week(snapshot), snapshot, _Index(), ROWS, None, NOW) is None  # type: ignore[arg-type]
    unread = replace(_week(snapshot), scored_at=None)
    assert check(unread, snapshot, _Index(), ROWS, _games(OVER_AT_READ), NOW) is None  # type: ignore[arg-type]


# What is remembered

BAD = Check(8, 2, 6.0)
GOOD = Check(8, 0, 0.0)


def test_the_off_mark_stands_until_a_later_read_matches_and_is_for_that_week() -> None:
    checks = Checks()
    assert checks.note("me", "L", 2026, 14, None, frozenset()) is False
    assert checks.note("me", "L", 2026, 14, BAD, frozenset({3})) is True
    assert checks.note("me", "L", 2026, 14, None, frozenset()) is True  # nothing to compare
    assert checks.note("me", "L", 2026, 15, None, frozenset()) is False  # another week
    assert checks.note("me", "M", 2026, 14, None, frozenset()) is False  # another league
    assert checks.note("me", "L", 2026, 14, GOOD, frozenset({3})) is False
    assert checks.note("me", "L", 2026, 14, None, frozenset()) is False


def test_one_warning_line_per_league_and_week_with_no_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    checks = Checks()
    with caplog.at_level(logging.WARNING):
        for found in (BAD, BAD, GOOD, BAD):
            checks.note("me", "league-9871", 2026, 14, found, frozenset())
        assert len(caplog.records) == 1
        checks.note("me", "league-9871", 2026, 15, BAD, frozenset())
    assert len(caplog.records) == 2
    assert "2 of 8 off" in caplog.text
    assert "9871" not in caplog.text


def test_the_summary_counts_leagues_and_the_rules_only_off_leagues_pay() -> None:
    checks = Checks()
    assert checks.summary() == {"checked": 0, "off": 0, "rules": {}}
    checks.note("me", "right", 2026, 14, GOOD, frozenset({3, 53}))
    checks.note("me", "off1", 2026, 14, BAD, frozenset({3, 92, 209}))
    checks.note("me", "off2", 2026, 14, BAD, frozenset({53, 92}))
    assert checks.summary() == {"checked": 3, "off": 2, "rules": {"92": 2, "209": 1}}


def test_only_so_many_leagues_are_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.lineups.espn_count.KEPT_LEAGUES", 2)
    checks = Checks()
    for league in ("a", "b", "c"):
        checks.note("me", league, 2026, 14, BAD, frozenset())
    assert checks.summary()["checked"] == 2
    assert checks.note("me", "a", 2026, 14, None, frozenset()) is False


def test_the_paying_rules_leave_out_rules_that_pay_nothing() -> None:
    rules: list[dict[str, Any]] = [
        {"statId": 3, "points": 0.04},
        {"statId": 4, "points": 0},
        {"statId": 99, "points": 0, "pointsOverrides": {"16": 1}},
    ]
    assert paying_rules(_snapshot(rules)) == frozenset({3, 99})


# The routes with a check


def _reads(actuals: list[float], *, broken: bool = False) -> tuple[list[Any], Any]:
    """The Lineup answer after each of several reads of a league whose Kansas City game is
    long over (ESPN says ``actual`` for player 1) and whose Buffalo game is on (their
    starter's)."""
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    read = datetime.now(UTC)
    games = WeekLines(
        {
            "KC": Game(None, None, True, read - timedelta(hours=5)),
            "BUF": Game(None, None, True, read + timedelta(minutes=30)),
        },
        read,
    )

    async def clocks(season: int, week: int) -> object:
        return [{"metadata": {**ON, "away_team": "BUF", "home_team": "DEN"}}]

    answers: list[Any] = []
    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.game_clock = GameClock(clocks)
        state.stat_lines = _stats(FEED)
        for actual in actuals:
            raw = _raw()
            for player in raw["players"]:
                if player["id"] == 11:
                    player["proTeamId"] = 2
                if player["id"] == 1:
                    player["actual"] = actual
            state.game_lines = _Lines(games, read)
            assert api.post(f"{route}/waivers", content=json.dumps(raw)).status_code == 200
            state.game_lines = _Lines(games, read + timedelta(minutes=90))
            response = api.get(f"{route}/lineup")
            assert response.status_code == 200, response.text
            answers.append(response.json())
        del state.game_lines  # the made-up schedule has no status for healthz to show
        health = api.get("/healthz").json()
    return answers, health


def test_an_off_league_shows_no_count_and_the_next_right_read_brings_it_back(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="ontheclock.lineups.espn_count"):
        (off, right), health = _reads([3.0, 17.2])
    assert "countedSince" not in off["live"]
    assert not [p for p in _players(off) if "line" in p]
    assert right["live"]["countedSince"]
    assert right["live"]["opponentPoints"] == pytest.approx(18.4)
    assert health["espnCount"] == {"checked": 1, "off": 0, "rules": {}}
    assert "finished games don't match" in caplog.text
    assert str(ESPN_LEAGUE) not in caplog.text


def test_health_says_how_many_leagues_were_off() -> None:
    _, health = _reads([3.0])
    assert health["espnCount"]["checked"] == 1
    assert health["espnCount"]["off"] == 1
    assert health["espnCount"]["rules"]["53"] == 1


def test_an_error_in_the_check_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*args: object) -> None:
        raise ValueError("made up")

    monkeypatch.setattr("ontheclock.api.espn_count.check", broken)
    (answer,), health = _reads([3.0])
    assert answer["live"]["countedSince"]
    assert health["espnCount"] == {"checked": 0, "off": 0, "rules": {}}
    assert "the check couldn't be made" in caplog.text


def test_healthz_says_nothing_of_the_count_to_a_reader_without_the_token() -> None:
    settings = Settings(
        environment="test", api_token=SecretStr("t" * 20), status_token=SecretStr("s" * 20)
    )
    with TestClient(create_app(settings)) as api:
        assert api.get("/healthz").json() == {"status": "ok"}
        sent = {"Authorization": "Bearer " + "s" * 20}
        assert api.get("/healthz", headers=sent).json()["espnCount"]["checked"] == 0


def test_one_accounts_bad_read_leaves_anothers_count_on() -> None:
    checks = Checks()
    assert checks.note("me", "L", 2026, 14, GOOD, frozenset({3})) is False
    assert checks.note("other", "L", 2026, 14, BAD, frozenset({3, 92})) is True
    # Nothing to compare in my next read: the other account's bad one doesn't count.
    assert checks.note("me", "L", 2026, 14, None, frozenset()) is False
    assert checks.note("other", "L", 2026, 14, None, frozenset()) is True
    # One league, off for somebody; no account is named.
    assert checks.summary() == {"checked": 1, "off": 1, "rules": {"3": 1, "92": 1}}


def test_a_deleted_accounts_checks_are_forgotten() -> None:
    checks = Checks()
    checks.note("me", "L", 2026, 14, BAD, frozenset())
    checks.note("other", "L", 2026, 14, BAD, frozenset())
    assert (checks.count("me"), checks.forget("me"), checks.count("me")) == (1, 1, 0)
    assert checks.note("me", "L", 2026, 14, None, frozenset()) is False
    assert checks.note("other", "L", 2026, 14, None, frozenset()) is True


def test_just_now_agrees_with_the_change_in_the_score_shown() -> None:
    route = f"/api/v1/espn/leagues/{ESPN_LEAGUE}"
    read = datetime.now(UTC)
    games = _games(read + timedelta(minutes=30))
    now = [read + timedelta(minutes=90)]
    rows = list(FEED)

    async def feed(season: int, week: int) -> object:
        return rows

    def theirs(body: dict[str, Any]) -> float:
        return float(next(p for p in _players(body) if p["playerId"] == "11")["scored"])

    with _api() as api:
        state = api.app.state  # type: ignore[attr-defined]
        state.game_lines = _Lines(games, read)
        assert api.post(f"{route}/waivers", content=json.dumps(_raw())).status_code == 200
        state.game_lines = _Lines(games, now[0])
        state.stat_lines = StatLines(feed, now=lambda: now[0])
        first = api.get(f"{route}/lineup/matchup").json()
        now[0] += timedelta(seconds=30)
        rows = [FEED[0], _row("s11", rec=7, rec_yd=104, rec_td=2, fum_lost=1)]
        second = api.get(f"{route}/lineup/matchup").json()
    assert first["moments"] == []
    (moment,) = second["moments"]
    assert (moment["playerId"], moment["side"]) == ("11", "theirs")
    assert moment["words"] == "20-yard touchdown catch"
    assert moment["points"] == pytest.approx(theirs(second) - theirs(first), abs=0.01)
