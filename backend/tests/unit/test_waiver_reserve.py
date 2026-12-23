"""The chance a player on reserve comes back, by games missed and injury (issue #679)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.api import waivers as api_waivers
from ontheclock.backtest.scoring import league_scoring
from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.domain.models import ScoringSettings
from ontheclock.main import create_app
from ontheclock.sessions.espn_players import PlayerListLimits, SleeperPlayerList
from ontheclock.waivers import reserve, reserve_fit
from ontheclock.waivers.espn import (
    EspnSnapshotPlayer,
    EspnWaiverSnapshot,
    SleeperStatus,
    live_player,
)
from ontheclock.waivers.espn_news import EspnNews, News, with_reserve_facts
from ontheclock.waivers.knowledge import Estimate, Knowledge
from ontheclock.waivers.knowledge import News as KnowledgeNews
from ontheclock.waivers.live import RESERVE_RETURN, LiveKnowledge, LivePlayer, live_players
from ontheclock.waivers.live_form import live_form
from ontheclock.waivers.service import WaiverService
from ontheclock.waivers.stats import SeasonStats
from tests.unit.test_espn_injury_news import (
    SEASON,
    SNAPSHOT,
    WEEK,
    Sleeper,
    _index,
    _payload,
)
from tests.unit.test_waiver_reports import _write_cache

SCORING = league_scoring(0.0)


def _player(injury: str | None, body: str | None = None, missed: int | None = None) -> LivePlayer:
    return LivePlayer("p", "p", Position.RB, "KC", injury, 0.0, 10.0, body_part=body, missed=missed)


@pytest.mark.parametrize(
    ("body", "group"),
    [
        ("Hamstring", "soft"),
        ("Calf", "soft"),
        ("Groin", "soft"),
        ("Quadriceps", "soft"),
        ("Quadricep", "soft"),  # the injury reports' spelling
        ("Knee", "knee"),
        ("Knee - MCL", "knee"),
        ("Achilles", "knee"),
        ("Pectoral", "knee"),
        ("Shoulder - AC Joint", "knee"),
        ("Ankle", "other"),
        ("Undisclosed", "other"),
        ("", "other"),
        (None, "other"),
        ("Knee/Ankle", "knee"),
        ("Hamstring, calf", "soft"),
    ],
)
def test_injury_groups(body: str | None, group: str) -> None:
    assert reserve.group(body) == group


@pytest.mark.parametrize(
    ("body", "ahead", "missed", "chance"),
    [
        ("Hamstring", 4, 0, 0.519),
        ("Knee", 4, 0, 0.217),
        ("Ankle", 4, 0, 0.169),
        (None, 4, 0, 0.169),
        ("Hamstring", 1, 3, 0.369),
        ("Ankle", 12, 0, 0.330),
        # Either side of SOON: the games-missed terms of their own stop after 2 weeks.
        ("Hamstring", 2, 0, 0.091),
        ("Hamstring", 3, 0, 0.409),
        ("Ankle", 1, 8, 0.035),  # nine or more games missed
    ],
)
def test_known_chances(body: str | None, ahead: int, missed: int, chance: float) -> None:
    assert reserve.return_chance(body, ahead, missed) == pytest.approx(chance, abs=0.0005)


def test_every_feature_has_a_weight() -> None:
    assert list(reserve.WEIGHTS) == reserve_fit.feature_names(body=True)


@pytest.mark.parametrize("tag", ["IR", "PUP"])
def test_a_torn_acl_or_achilles_ends_the_season_on_reserve(tag: str) -> None:
    for body in ("Knee - ACL", "Knee - ACL + MCL", "Achilles"):
        for missed in (None, 0, 5):
            assert _player(tag, body, missed).return_chance(9) == 0.0
    assert reserve.return_chance("Knee - ACL", 1, 3) == 0.0
    assert _player(tag, "Knee", 0).return_chance(9) == reserve.return_chance("Knee", 9, 0) > 0


def test_without_games_missed_the_one_table_stands() -> None:
    assert _player("IR", "Hamstring").return_chance(2) == RESERVE_RETURN[1]
    assert _player("IR", "Hamstring").return_chance(30) == RESERVE_RETURN[-1]
    assert _player("IR", "Hamstring", 2).return_chance(2) == reserve.return_chance(
        "Hamstring", 2, 2
    )


@pytest.mark.parametrize("tag", [None, "Questionable", "Out", "Doubtful", "Sus"])
def test_nothing_changes_off_reserve(tag: str | None) -> None:
    for ahead in range(1, 6):
        plain = _player(tag).return_chance(ahead)
        assert _player(tag, "Knee - ACL", 3).return_chance(ahead) == plain


def _rows(week: int | None, ids: tuple[str, ...], **player: Any) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {
                "player_id": pid,
                "week": week,
                "stats": {"pts_std": 10.0},
                "player": {"position": "RB", "team": "KC", **player},
            }
            for pid in ids
        ]
    )


def test_sleepers_body_part_is_read() -> None:
    rows = _rows(4, ("a",), injury_status="IR", injury_body_part="Hamstring")
    players = live_players(rows, None, [], SCORING)
    assert players["a"].body_part == "Hamstring"


@pytest.mark.parametrize(("played", "missed"), [(3, 0), (2, 1), (1, 2)])
def test_a_sleeper_league_reads_games_missed_from_its_stats(played: int, missed: int) -> None:
    weeks = [_rows(w, ("p", "other") if w <= played else ("other",)) for w in (1, 2, 3)]
    player = _player("IR", "Hamstring")
    form = live_form(
        week=4, weekly=weeks, season=_rows(None, ("p",)), players={"p": player}, scoring=SCORING,
        sleeper_weight=1.0,
    )  # fmt: skip
    want = reserve.return_chance("Hamstring", 2, missed) * form.per_game("p", 4)
    assert form.outlook("p", 6, 4) == pytest.approx(want)


def test_in_week_one_nobody_has_missed_a_game() -> None:
    player = _player("PUP", "Calf")
    form = live_form(
        week=1, weekly=[], season=_rows(None, ("p",)), players={"p": player}, scoring=SCORING
    )
    want = reserve.return_chance("Calf", 5, 0) * form.per_game("p", 1)
    assert form.outlook("p", 6, 1) == pytest.approx(want)


def test_a_player_the_stats_dont_know_takes_the_table() -> None:
    weeks = [_rows(w, ("other",)) for w in (1, 2, 3)]
    player = _player("IR", "Hamstring")
    form = live_form(week=4, weekly=weeks, season=[], players={"p": player}, scoring=SCORING)
    assert form.outlook("p", 6, 4) == pytest.approx(RESERVE_RETURN[1] * form.per_game("p", 4))


# ------------------------------------------------------------------------ ESPN

HURT = 3139477
"""A quarterback in the league fixture."""


def _espn(status: str) -> EspnSnapshotPlayer:
    return EspnSnapshotPlayer(
        id=HURT, full_name="A B", default_position_id=1, injury_status=status, season_per_game=8.0
    )


def _news(body: str | None, history: Knowledge | None = None) -> tuple[News, str]:
    index = _index()
    found = index.by_espn_id(HURT)
    key = found.player_id if found else "p"
    if not found:
        index = type(index).from_payload(
            {"p": {"full_name": "A B", "position": "QB", "espn_id": HURT}}
        )
    rows = _rows(4, (key,), injury_body_part=body)
    news = News(False, {r.player_id: r for r in rows}, datetime.now(UTC), index, history, 4)
    return news, key


def _history(key: str) -> Knowledge:
    weeks = [_rows(w, (key, "other") if w == 1 else ("other",)) for w in (1, 2, 3)]
    stats = SeasonStats.build(weeks, _rows(None, (key,)), ScoringSettings())
    return Knowledge(stats, KnowledgeNews.RESULTS, estimate=Estimate.FORM)


def test_an_espn_player_on_reserve_gets_sleepers_injury_and_games_missed() -> None:
    news, key = _news("Knee - ACL")
    news = replace(news, history=_history(key))
    facts = with_reserve_facts({}, [_espn("INJURY_RESERVE")], news)
    assert facts == {
        HURT: SleeperStatus(None, projected=False, newer=False, body_part="Knee - ACL", missed=2)
    }
    player = live_player(_espn("INJURY_RESERVE"), 4, facts[HURT])
    # ESPN's own status stays, and the person isn't told it changed.
    assert (player.injury, player.status_changed, player.missed) == ("IR", False, 2)
    assert player.return_chance(3) == 0.0
    # Waivers, trades and the Lineup tab all build players this way.
    later = LiveKnowledge(4, {str(HURT): player}).outlook(str(HURT), 7, 4)
    assert later == 0.0


def test_newer_news_keeps_its_status_and_gains_the_facts() -> None:
    news, key = _news("Hamstring")
    news = replace(news, history=_history(key))
    newer = {HURT: SleeperStatus("IR", projected=False)}
    facts = with_reserve_facts(newer, [_espn("ACTIVE")], news)
    assert facts[HURT] == SleeperStatus("IR", projected=False, body_part="Hamstring", missed=2)
    player = live_player(_espn("ACTIVE"), 4, facts[HURT])
    assert (player.status, player.status_changed) == ("ir", True)
    assert player.return_chance(2) == reserve.return_chance("Hamstring", 2, 2)


@pytest.mark.parametrize("status", ["ACTIVE", "OUT", "QUESTIONABLE"])
def test_nothing_is_added_off_reserve(status: str) -> None:
    news, _ = _news("Hamstring")
    assert with_reserve_facts({}, [_espn(status)], news) == {}


def test_no_match_or_no_facts_adds_nothing() -> None:
    news, _ = _news(None)
    assert with_reserve_facts({}, [_espn("INJURY_RESERVE")], news) == {}
    stranger = _espn("INJURY_RESERVE").model_copy(update={"id": 1, "full_name": "No One"})
    news, _ = _news("Hamstring")
    assert with_reserve_facts({}, [stranger], news) == {}
    assert with_reserve_facts({}, [_espn("INJURY_RESERVE")], replace(news, players=None)) == {}


class _Stats:
    """The two reads ``season_history`` makes."""

    def __init__(self, down: bool = False) -> None:
        self.down = down

    async def get_season_projections(self, season: str, **_: Any) -> list[SleeperStatRow]:
        return _rows(None, ("p",))

    async def get_week_stats(self, season: str, week: int, **_: Any) -> list[SleeperStatRow]:
        if self.down:
            raise OSError("down")
        return _rows(week, ("p",) if week == 1 else ("other",))


@pytest.mark.parametrize(("down", "form"), [(False, True), (True, True), (False, False)])
def test_the_servers_season_history(down: bool, form: bool) -> None:
    service = WaiverService(_Stats(down), in_season_form=form)  # type: ignore[arg-type]
    history = asyncio.run(service.season_history("2026", 3))
    if down or not form:
        assert history is None
    else:
        assert history is not None
        assert history.history("p", 3)[0] == 1


class _SlowStats(Sleeper):
    """The news fake, with this season's games too."""

    hang_stats = 0.0

    async def get_season_projections(self, season: str, **_: Any) -> list[SleeperStatRow]:
        return _rows(None, ("p",))

    async def get_week_stats(self, season: str, week: int, **_: Any) -> list[SleeperStatRow]:
        await asyncio.sleep(self.hang_stats)
        return _rows(week, ("p",))


async def _players() -> Any:
    return _payload()


@pytest.mark.parametrize("slow", [False, True])
async def test_slow_games_never_cost_the_injury_news(slow: bool) -> None:
    sleeper = _SlowStats()
    sleeper.hang_stats = 5.0 if slow else 0.0
    service = WaiverService(sleeper)  # type: ignore[arg-type]
    read_seconds = 30.0  # the news may take all it needs: a busy runner can't cost it
    news_is_in = False

    async def players() -> Any:
        nonlocal news_is_in
        news_is_in = True
        return _payload()

    def clock() -> float:
        # The games get the time left of the same read, which here is gone once the news
        # is in: the games alone run into the limit, never the news (no real waiting).
        return read_seconds + 1.0 if slow and news_is_in else 0.0

    listed = SleeperPlayerList(players, PlayerListLimits(min_players=0))
    news = EspnNews(service, listed, read_seconds=read_seconds, monotonic=clock)
    found = await news.read(SEASON, WEEK, 0.0)
    assert found is not None
    assert found.rows
    assert (found.history is None) is slow
    if not slow:
        assert found.week == WEEK


def test_the_server_adds_the_facts_to_the_statuses() -> None:
    news, key = _news("Hamstring")
    news = replace(news, history=_history(key))
    snapshot = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    hurt = [
        p.model_copy(update={"injury_status": "INJURY_RESERVE"}) if p.id == HURT else p
        for p in snapshot.players
    ]
    snapshot = snapshot.model_copy(update={"players": hurt})
    app = create_app(Settings(environment="test", espn_injury_news=True))
    statuses = api_waivers._from_sleeper(app, snapshot, news, datetime.now(UTC)).statuses
    assert (statuses[HURT].body_part, statuses[HURT].missed) == ("Hamstring", 2)


# ------------------------------------------------------------------------ the fit


def _tables(season: int) -> dict[tuple[str, int], list[dict[str, str]]]:
    """Four backs who go on reserve in week 3; two come back in week 6."""
    ids = ("a", "b", "c", "d")
    rosters = [
        {
            "season": str(season), "game_type": "REG", "position": "RB", "team": "KC",
            "week": str(w), "gsis_id": p, "pfr_id": f"pfr-{p}",
            "status": "RES" if 3 <= w <= 5 else "ACT", "status_description_abbr": "A01",
        }
        for p in ids
        for w in range(1, 9)
    ]  # fmt: skip
    snaps = [
        {
            "game_id": f"{w}", "season": str(season), "game_type": "REG", "week": str(w),
            "player": p, "pfr_player_id": f"pfr-{p}", "team": "KC", "offense_pct": "0.8",
            "offense_snaps": "50" if w < 3 or (w >= 6 and p in "ab") else "0",
        }
        for p in (*ids, "x")
        for w in range(1, 9)
    ]  # fmt: skip
    injuries = [
        {
            "season": str(season), "week": "2", "team": "KC", "gsis_id": p, "report_status": "Out",
            "report_primary_injury": "Hamstring" if p in "ab" else "",
            "practice_primary_injury": "Knee",
        }
        for p in ids
    ]  # fmt: skip
    return {
        ("weekly_rosters", season): rosters,
        ("snap_counts", season): snaps,
        ("injuries", season): injuries,
    }


def test_the_rows() -> None:
    tables = _tables(2025)
    rows, shares = reserve_fit.rows_for(
        2025,
        tables["weekly_rosters", 2025],
        tables["snap_counts", 2025],
        tables["injuries", 2025],
        {},
    )
    first = [r for r in rows if r.player == "a" and r.games == 1]
    assert [(r.ahead, r.played, r.injury) for r in first] == [
        (1, False, "Hamstring"),
        (2, False, "Hamstring"),
        (3, True, "Hamstring"),
        (4, True, "Hamstring"),
        (5, True, "Hamstring"),
    ]
    assert {r.injury for r in rows if r.player == "c"} == {"Knee"}
    assert shares["a"] == pytest.approx(0.8)


def test_the_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    tables: dict[tuple[str, int | None], list[dict[str, str]]] = {}
    for season in range(2021, 2027):
        for key, rows in _tables(season).items():
            tables[key] = rows
    _write_cache(tmp_path, tables)
    args = ["backtest", "reserve-fit", "--nflverse", str(tmp_path)]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "weeks ahead up to 4:" in out
    assert "games missed and injury" in out
    assert '"soft":' in out
    with pytest.raises(SystemExit, match="nflverse fetch"):
        cli.main([*args[:-1], str(tmp_path / "nothing")])


def test_nothing_to_fit_or_score() -> None:
    with pytest.raises(ValueError, match="no rows to fit"):
        reserve_fit.fit([])
    with pytest.raises(ValueError, match="no rows to score"):
        reserve_fit.score([], [])
