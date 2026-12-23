"""The whole path from downloaded files to numbers, on a made-up league."""

import csv
import io
from datetime import date
from pathlib import Path

import httpx
import pytest

from ontheclock.nflverse.cache import Cache
from ontheclock.waivers.own_week import OwnWeekStore, UnavailableError, forecast
from tests.own_week_helpers import PLAYERS, YEAR, games, inputs, sleeper

WEEK = 5


def _csv(columns: list[str], rows: list[dict[str, object]]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def _table(rows: list[dict[str, object]]) -> bytes:
    return _csv(list(rows[0]), rows)


def _files(season_weeks: int = WEEK - 1, *, ranks_date: str = "2025-08-29") -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    data = inputs()
    for season, weeks in ((data.season, season_weeks), (data.earlier[0], 6)):
        for year in [season.year] if season.year == YEAR else range(YEAR - 4, YEAR):
            lines = [x for x in season.lines if x.week <= weeks]
            out[f"stats_player_week_{year}.csv"] = _table(
                [
                    {
                        "player_id": x.player,
                        "season": year,
                        "week": x.week,
                        "season_type": "REG",
                        "position": x.position,
                        "team": x.team,
                        "opponent_team": x.opponent,
                        "fantasy_points_ppr": x.ppr,
                        "passing_interceptions": x.interceptions,
                        "attempts": x.attempts,
                        "carries": x.carries,
                        "targets": x.targets,
                        "sacks_suffered": x.sacks,
                        "passing_epa": x.epa,
                    }
                    for x in lines
                ]
            )
            out[f"ep_weekly_{year}.csv"] = _table(
                [
                    {
                        "season": year,
                        "week": x.week,
                        "player_id": x.player,
                        "posteam": x.team,
                        "total_fantasy_points_exp": x.ppr * 0.9,
                    }
                    for x in lines
                ]
            )
            out[f"snap_counts_{year}.csv"] = _table(
                [
                    {
                        "game_id": "g",
                        "season": year,
                        "week": s.week,
                        "game_type": "REG",
                        "player": s.pfr_id,
                        "pfr_player_id": s.pfr_id,
                        "team": s.team,
                        "position": s.position,
                        "offense_snaps": s.snaps,
                        "offense_pct": s.share,
                    }
                    for s in season.snaps
                    if s.week <= weeks
                ]
            )
    out[f"roster_weekly_{YEAR}.csv"] = _table(
        [
            {
                "season": YEAR,
                "week": r.week,
                "game_type": "REG",
                "team": r.team,
                "position": r.position,
                "gsis_id": r.player,
                "status": r.status,
                "pfr_id": r.pfr_id,
                "sleeper_id": r.sleeper_id,
                "birth_date": r.birth_date,
                "entry_year": r.entry_year,
                "draft_number": r.draft_number,
            }
            for r in data.rosters
        ]
    )
    out[f"injuries_{YEAR}.csv"] = _table(
        [
            {
                "season": YEAR,
                "week": i.week,
                "game_type": "REG",
                "team": "AAA",
                "position": "WR",
                "gsis_id": i.player,
                "report_status": i.report,
                "practice_status": i.practice,
            }
            for i in data.injuries
        ]
    )
    out["games.csv"] = _table(
        [
            {
                "game_id": f"{YEAR}_{g.week}",
                "season": YEAR,
                "week": g.week,
                "game_type": "REG",
                "gameday": g.day,
                "home_team": g.team,
                "away_team": g.opponent,
                "spread_line": g.spread,
                "total_line": g.total,
                "roof": "outdoors",
                "wind": g.wind,
                "temp": g.temp,
                "home_qb_id": "q1",
                "away_qb_id": "q3",
            }
            for g in games()
            if g.home
        ]
    )
    out["db_playerids.csv"] = _table(
        [
            {
                "gsis_id": p,
                "sleeper_id": sleeper(p),
                "fantasypros_id": "fp-" + p,
                "pfr_id": "pfr-" + p,
                "position": position,
            }
            for p, (_, position, _) in PLAYERS.items()
        ]
    )
    out["db_fpecr_latest.csv"] = _table(
        [
            {
                "id": "fp-" + p,
                "pos": position,
                "ecr": rank,
                "ecr_type": "rp",
                "page_type": f"redraft-{position.lower()}",
                "fp_page": f"/nfl/rankings/{position.lower()}-cheatsheets.php",
                "scrape_date": ranks_date,
            }
            for p, (_, position, rank) in PLAYERS.items()
        ]
    )
    return out


class Site:
    def __init__(self) -> None:
        self.files = _files()
        self.fail: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[1]
        if name in self.fail:
            raise httpx.ReadTimeout("slow")
        if name not in self.files:
            return httpx.Response(404)
        return httpx.Response(200, content=self.files[name])


@pytest.fixture
def site() -> Site:
    return Site()


def _store(root: Path, site: Site) -> OwnWeekStore:
    client = httpx.Client(transport=httpx.MockTransport(site))
    return OwnWeekStore(root, cache=Cache(root, client=client, sleep=lambda _: None))


def test_files_to_numbers(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    assert store.refresh(YEAR) == []
    made = forecast(store.load(YEAR), WEEK)
    assert set(made.players) == {sleeper(p) for p in PLAYERS}


def test_nothing_fetched(tmp_path: Path, site: Site) -> None:
    with pytest.raises(UnavailableError):
        _store(tmp_path, site).load(YEAR)


def test_a_timeout_keeps_the_copy_held(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    before = forecast(store.load(YEAR), WEEK)
    site.fail = set(site.files)
    assert "schedules" in store.refresh(YEAR)
    assert forecast(store.load(YEAR), WEEK) == before


def test_a_cut_off_file_does_not_replace_a_whole_one(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    name = f"stats_player_week_{YEAR}.csv"
    whole = site.files[name]
    site.files[name] = whole[: len(whole) // 2]
    assert store.refresh(YEAR) == [f"player_stats {YEAR}"]
    forecast(store.load(YEAR), WEEK)


def test_a_cut_off_first_copy_is_noticed_as_behind(tmp_path: Path, site: Site) -> None:
    name = f"stats_player_week_{YEAR}.csv"
    site.files[name] = site.files[name][: len(site.files[name]) // 2]
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    with pytest.raises(UnavailableError, match="behind"):
        forecast(store.load(YEAR), WEEK)


@pytest.mark.parametrize(
    "name", [f"snap_counts_{YEAR}.csv", f"injuries_{YEAR}.csv", f"roster_weekly_{YEAR}.csv"]
)
def test_files_it_can_do_without(tmp_path: Path, site: Site, name: str) -> None:
    del site.files[name]
    store = _store(tmp_path, site)
    # Not published (yet) and no copy held: listed apart, not a failure.
    assert store.refresh(YEAR) == []
    assert len(store.unpublished) == 1
    forecast(store.load(YEAR), WEEK, teams={sleeper("r1"): "AAA"})


def test_week_one_before_the_season_has_files(tmp_path: Path, site: Site) -> None:
    for name in list(site.files):
        if name.startswith(("stats_", "ep_", "snap_")) and str(YEAR) in name:
            del site.files[name]
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    assert forecast(store.load(YEAR), 1).players


def test_the_preseason_ranks_are_kept_after_they_leave_the_file(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    site.files["db_fpecr_latest.csv"] = _files(ranks_date="2025-10-03")["db_fpecr_latest.csv"]
    store.refresh(YEAR)
    assert store.load(YEAR).ranks["q1"] == 1


def test_an_in_season_scrape_is_not_taken_for_preseason(tmp_path: Path, site: Site) -> None:
    site.files = _files(ranks_date=date(YEAR, 10, 3).isoformat())
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    with pytest.raises(UnavailableError, match="ranks"):
        forecast(store.load(YEAR), WEEK)


def test_damaged_saved_ranks(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    (tmp_path / f"preseason-ranks-{YEAR}.json").write_text("{")
    assert store.load(YEAR).ranks == {}


def test_an_older_scrape_does_not_replace_the_ranks_held(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    older = _files(ranks_date="2025-08-20")["db_fpecr_latest.csv"]
    site.files["db_fpecr_latest.csv"] = older.replace(b"fp-q1,QB,3.0", b"fp-q1,QB,99.0")
    store.refresh(YEAR)
    assert store.load(YEAR).ranks["q1"] == 1


def test_the_spread_is_turned_round_for_the_away_team(tmp_path: Path, site: Site) -> None:
    store = _store(tmp_path, site)
    store.refresh(YEAR)
    spreads = {g.team: g.spread for g in store.load(YEAR).games if g.week == 1}
    assert spreads == {"AAA": 3.0, "BBB": -3.0}
