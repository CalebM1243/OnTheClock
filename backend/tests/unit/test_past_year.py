"""Draft a past year (#3108): the year read from its two sources, the draft and the season
from a seed, and the routes. Made-up players throughout."""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ontheclock.api import past_year
from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.past_year import data, play
from ontheclock.past_year.data import LAST, Man, Year, Years, YearUnavailableError
from ontheclock.past_year.kept import MAX_PER_ACCOUNT, PastDrafts
from ontheclock.sealing import DataKey

ROOT = Path(__file__).resolve().parents[3]
SHARED = ROOT / "clients" / "tests" / "fixtures" / "past-year-draft.json"
PATTERN = ("RB", "WR", "WR", "RB", "TE", "WR", "RB", "QB")
SEED = "abcdef0123456789"


def man(n: int, position: str, **changes: Any) -> Man:
    weeks = {w: (round(20 - n / 12 + (n * w) % 7, 2), float(n % 5)) for w in range(1, 18)}
    bye = 5 + n % 8
    made = Man(
        id=f"m{n:03}",
        name=f"Player {n}",
        position=position,
        club="KC",
        bye=bye,
        picks={s: (float(n), 1 + n / 12) for s in ("ppr", "half", "std")},
        off=(bye,),
        weeks={w: line for w, line in weeks.items() if w != bye},
        places={"ppr": n // 3 + 1, "half": n // 3 + 1, "std": n // 3 + 1},
    )
    return replace(made, **changes)


def year(number: int = 2023, men: int = 176) -> Year:
    return Year(number, tuple(man(n, PATTERN[n % 8]) for n in range(1, men + 1)))


def setup_(**changes: Any) -> play.Setup:
    return replace(play.Setup(SEED, 2023, "ppr", 12, 5), **changes)


def my_picks(found: Year, setup: play.Setup) -> list[str]:
    """The person takes the best usual pick a computer team would."""
    usual, room = play.by_usual_pick(found, setup.scoring), play.room_list(found, setup)
    held = {seat: Counter[str]() for seat in range(1, setup.teams + 1)}
    gone: set[str] = set()
    out = []
    for no in range(1, setup.teams * play.ROUNDS + 1):
        seat = play.seat_at(no, setup.teams)
        order = usual if seat == setup.seat else room
        one = next(m for m in order if m.id not in gone and play.wants(held[seat], m.position))
        gone.add(one.id)
        held[seat][one.position] += 1
        if seat == setup.seat:
            out.append(one.id)
    return out


# ----------------------------------------------------------------------- the draft


@pytest.mark.parametrize("teams", play.SIZES)
def test_every_computer_team_fills_its_line_up_first_and_its_bench_after(teams: int) -> None:
    found, setup = year(), setup_(teams=teams)
    taken = play.draft(found, setup, my_picks(found, setup))
    assert len({t.man.id for t in taken}) == len(taken) == teams * play.ROUNDS
    for seat in range(1, teams + 1):
        his = [t.man.position for t in taken if t.seat == seat]
        assert len(his) == play.ROUNDS
        starters = Counter(his[: play.STARTERS])
        assert starters["QB"] == starters["TE"] == 1
        assert starters["RB"] + starters["WR"] == 6
        assert all(Counter(his)[p] <= most for p, most in play.MOST.items())


def test_the_same_seed_gives_the_same_draft_and_season_and_another_seed_another() -> None:
    found, setup = year(), setup_()
    picks = my_picks(found, setup)
    assert play.play(found, setup, picks) == play.play(found, setup, picks)
    assert play.room_list(found, setup) != play.room_list(found, setup_(seed="another0seed"))


def test_the_room_wants_a_man_about_when_he_usually_went() -> None:
    found = year()
    places = [
        [m.id for m in play.room_list(found, setup_(seed=f"seed{n:04}"))].index("m060")
        for n in range(200)
    ]
    assert 57 <= sum(places) / 200 + 1 <= 63
    assert len(set(places)) > 5


def test_a_pick_that_was_gone_or_too_few_picks_is_refused() -> None:
    found, setup = year(), setup_()
    picks = my_picks(found, setup)
    first = play.draft(found, setup, picks)[0].man.id
    for wrong in ([first, *picks[1:]], ["nobody", *picks[1:]], picks[:-1], [picks[0], *picks[:-1]]):
        with pytest.raises(play.BadDraftError):
            play.draft(found, setup, wrong)


def test_a_surprise_is_one_year_for_a_seed_and_half_a_point_only_where_there_is_a_list() -> None:
    seeds = [f"seed{n:04}" for n in range(400)]
    assert {play.surprise(s, "ppr", LAST) for s in seeds} == set(range(2015, LAST + 1))
    assert {play.surprise(s, "half", LAST) for s in seeds} == set(range(2018, LAST + 1))
    assert play.surprise(SEED, "ppr") == play.surprise(SEED, "ppr")
    assert {play.random_seat(s, 8) for s in seeds} == set(range(1, 9))


def test_the_page_draws_the_same_draft() -> None:
    """``clients/tests/past-year-draft.test.ts`` plays the same file. To write it again:
    ``WRITE_SHARED=1 pytest tests/unit/test_past_year.py``."""
    found = year()
    drafts = []
    for teams, seat in ((8, 1), (10, 10), (12, 5)):
        setup = setup_(teams=teams, seat=seat)
        usual = [m.id for m in play.by_usual_pick(found, "ppr")]
        picks = my_picks(found, setup)
        if teams == 10:  # a person may take five quarterbacks; the rest go on
            gone = {t.man.id for t in play.draft(found, setup, picks)}
            picks[8:] = [m.id for m in found.men if m.position == "QB" and m.id not in gone][:5]
        taken = play.draft(found, setup, picks)
        drafts.append(
            {
                "teams": teams,
                "seat": seat,
                "positions": [m.position for m in play.by_usual_pick(found, "ppr")],
                "room": [usual.index(m.id) for m in play.room_list(found, setup)],
                "picks": [usual.index(p) for p in picks],
                "taken": [usual.index(t.man.id) for t in taken],
            }
        )
    if os.environ.get("WRITE_SHARED"):
        SHARED.write_text(json.dumps(drafts, separators=(",", ":")) + "\n")
    assert json.loads(SHARED.read_text()) == drafts


# ---------------------------------------------------------------------- the season


def test_a_man_on_his_bye_never_starts() -> None:
    one = man(1, "QB", off=(7,), weeks={6: (10.0, 0.0), 8: (12.0, 0.0)})
    assert [play.can_start(one, w) for w in (6, 7, 8)] == [True, False, True]


def test_the_first_game_he_misses_he_may_start_and_after_that_he_is_known_to_be_out() -> None:
    line = (10.0, 0.0)
    one = man(1, "RB", off=(6,), weeks={1: line, 2: line, 5: line, 9: line})
    can = {w: play.can_start(one, w) for w in range(1, 11)}
    assert can[3]  # missed week 3
    assert not can[4]  # then known
    assert can[5]
    assert not can[6]  # his bye
    assert can[7]  # he played in the game before his bye, so week 7 was the first missed
    assert not can[8]
    assert can[9]
    # Hurt before the season: week 1 is the first game missed.
    never = replace(one, weeks={})
    assert play.can_start(never, 1)
    assert not any(play.can_start(never, w) for w in range(2, 11))


def test_a_started_man_who_didnt_play_gives_nothing_and_an_empty_spot_stays_empty() -> None:
    hurt = man(1, "QB", off=(), weeks={1: (20.0, 0.0), 2: (20.0, 0.0)})
    line = play.line_up([hurt], 3, "ppr", {hurt.id: 15.0})
    assert (line[0].slot, line[0].man, line[0].points) == ("QB", hurt, 0.0)
    assert [s.man for s in line[1:]] == [None] * 7
    assert play.line_up([hurt], 4, "ppr", {hurt.id: 15.0})[0].man is None


def test_the_usual_pick_decides_until_three_games_and_never_the_week_itself() -> None:
    weeks = {w: (points, 0.0) for w, points in enumerate((1.0, 1.0, 1.0, 40.0), start=1)}
    one = man(1, "WR", off=(), weeks=weeks)
    assert play.expected(one, 1, "ppr", 15.0) == 15.0
    assert play.expected(one, 3, "ppr", 15.0) == 15.0
    assert play.expected(one, 4, "ppr", 15.0) == 1.0  # not the 40 of week 4


def test_catches_count_as_the_scoring_says() -> None:
    one = man(1, "WR", weeks={1: (10.0, 6.0)})
    assert [one.points(1, s) for s in ("ppr", "half", "std")] == [16.0, 13.0, 10.0]
    assert one.points(2, "ppr") is None


@pytest.mark.parametrize(
    ("number", "regular", "last"), [(2019, 13, 15), (2020, 13, 15), (2021, 14, 16)]
)
def test_a_year_of_sixteen_games_ends_a_week_earlier(number: int, regular: int, last: int) -> None:
    found, setup = year(number), setup_(year=number)
    season = play.play(found, setup, my_picks(found, setup))
    assert [w.week for w in season.weeks] == list(range(1, last + 1))
    assert [w.week for w in season.weeks if w.playoffs] == [regular + 1, regular + 2]
    table = season.weeks[-1].table
    assert all(s.wins + s.losses + s.ties == regular for s in table)
    assert [len(w.games) for w in season.weeks[-2:]] == [2, 1]


@pytest.mark.parametrize("teams", play.SIZES)
def test_everybody_plays_everybody_before_anyone_twice(teams: int) -> None:
    rows = play.fixtures(setup_(teams=teams), 14)
    assert all(sorted(s for pair in row for s in pair) == list(range(1, teams + 1)) for row in rows)
    met = Counter(frozenset(pair) for row in rows[: teams - 1] for pair in row)
    assert len(met) == teams * (teams - 1) // 2
    assert set(met.values()) == {1}


def test_the_order_at_the_end_is_the_playoffs_then_the_table() -> None:
    found, setup = year(), setup_()
    season = play.play(found, setup, my_picks(found, setup))
    semis, final = season.weeks[-2].games, season.weeks[-1].games[0]
    table = [s.seat for s in season.weeks[-1].table]
    assert [(g.home, g.away) for g in semis] == [(table[0], table[3]), (table[1], table[2])]
    assert season.champion == season.order[0] == final.winner
    assert season.order[1] in (final.home, final.away)
    assert set(season.order[:4]) == set(table[:4])
    assert list(season.order[4:]) == table[4:]


def test_a_level_game_is_a_tie_and_a_level_playoff_game_goes_to_the_better_place() -> None:
    line = (play.Started("QB", None, 10.0),)
    lines = {1: line, 2: line}
    assert play._game(lines, 1, 2).winner is None
    assert play._playoff(lines, 1, 2, {1: 3, 2: 0}).winner == 2


def test_a_tie_is_half_a_win_and_a_level_table_goes_by_points_then_the_earlier_pick() -> None:
    table = {
        1: play.Standing(1, wins=1, losses=1, points=90),
        2: play.Standing(2, ties=2, points=100),
        3: play.Standing(3, wins=1, losses=1, points=100),
        4: play.Standing(4, losses=2, points=300),
    }
    assert [s.seat for s in play._sorted(table)] == [2, 3, 1, 4]


def test_the_best_and_the_worst_pick_go_by_how_far_he_finished_from_where_he_was_drafted() -> None:
    found, setup = year(), setup_()
    picks = my_picks(found, setup)
    far = {picks[7]: {"ppr": 1}, picks[0]: {}}  # a late pick finished first, the first never played
    men = tuple(
        replace(m, places=far[m.id], weeks={} if not far[m.id] else m.weeks) if m.id in far else m
        for m in found.men
    )
    season = play.play(Year(2023, men), setup, picks)
    assert season.best.taken.man.id == picks[7]
    assert season.worst.taken.man.id == picks[0]
    assert (season.worst.finished, season.worst.points, season.worst.games) == (None, 0.0, 0)


def test_the_man_passed_on_went_within_five_picks_to_another_team() -> None:
    found, setup = year(), setup_()
    picks = my_picks(found, setup)
    season = play.play(found, setup, picks)
    passed = season.passed_on
    assert passed is not None
    assert 0 < passed.man.taken.no - passed.mine.taken.no <= play.AFTER
    assert passed.man.taken.seat != setup.seat
    assert passed.man.points > passed.mine.points
    assert (passed.man.taken.man.position == "QB") == (passed.mine.taken.man.position == "QB")


# ------------------------------------------------------------- a year from its sources


def _row(
    pid: str, name: str, position: str, week: int, club: str = "KC", **stats: float
) -> dict[str, str]:
    row = {
        "player_id": pid,
        "player_display_name": name,
        "position": position,
        "week": str(week),
        "team": club,
        "season_type": "REG",
    }
    return row | {key: str(value) for key, value in stats.items()}


def _listed(name: str, position: str, adp: float, club: str = "KC") -> dict[str, Any]:
    return {"name": name, "position": position, "adp": adp, "stdev": 2.0, "team": club, "bye": 1}


def _crowd(count: int = 160) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Enough others for a draft of twelve, each with a name of his own."""

    def name(n: int) -> str:
        return f"Crowd {chr(97 + n // 26)}{chr(97 + n % 26)}"

    clubs = ("KC", "BUF")
    return (
        [_listed(name(n), PATTERN[n % 8], 20.0 + n, clubs[n % 2]) for n in range(count)],
        [
            _row(f"c{n}", name(n), PATTERN[n % 8], week, clubs[n % 2], rushing_yards=50 + n)
            for n in range(count)
            for week in range(1, 5)
            if (clubs[n % 2], week) != ("KC", 3)  # KC's bye
        ],
    )


def _joined(
    listed: list[dict[str, Any]], rows: list[dict[str, str]], number: int = 2023
) -> dict[str, Man]:
    players, games = _crowd()
    picks = {"ppr": [*listed, *players], "std": players}
    return {m.name: m for m in data.join(number, picks, data.played_in([*rows, *games])).men}


def test_names_are_joined_without_suffix_and_initials_and_by_the_known_nicknames() -> None:
    found = _joined(
        [
            _listed("AJ Brown", "WR", 3),
            _listed("Hollywood Brown", "WR", 4),
            _listed("Joe Mixon Jr.", "RB", 5),
        ],
        [
            _row(
                "1",
                "A.J. Brown",
                "WR",
                1,
                receptions=5,
                receiving_yards=80,
                receiving_tds=1,
                targets=6,
            ),
            _row("2", "Marquise Brown", "WR", 1, receptions=1, targets=1),
            _row("3", "Joe Mixon", "RB", 1, carries=9),
        ],
    )
    assert found["A.J. Brown"].points(1, "ppr") == 19.0
    assert found["A.J. Brown"].points(1, "std") == 14.0
    assert {"Marquise Brown", "Joe Mixon"} <= set(found)


def test_another_man_of_the_same_name_is_not_him_but_a_receiver_filed_as_a_corner_is() -> None:
    found = _joined(
        [_listed("Mike Hill", "WR", 3), _listed("Two Way", "WR", 4)],
        [
            _row("d", "Mike Hill", "DB", 1),
            _row("t", "Two Way", "CB", 1, receptions=4, targets=6, receiving_yards=40),
        ],
    )
    missed = found["Mike Hill"]
    assert (missed.weeks, missed.places) == ({}, {})  # out all year: a real 0
    assert (missed.bye, missed.off) == (3, (3,))
    assert found["Two Way"].points(1, "ppr") == 8.0
    assert found["Two Way"].places["ppr"] >= 1


def test_a_man_who_changed_clubs_is_off_when_the_club_he_is_at_is() -> None:
    found = _joined(
        [_listed("Moved Man", "RB", 3)],
        [
            _row("m", "Moved Man", "RB", 1, "BUF", carries=1),
            _row("m", "Moved Man", "RB", 2, "KC", carries=1),
        ],
    )
    his = found["Moved Man"]
    assert (his.club, his.bye, his.off) == ("BUF", None, (3,))  # KC has no game in week 3


def test_a_club_goes_by_its_name_then() -> None:
    row = _row("r", "Old Raider", "QB", 1, "LV", attempts=1)
    assert _joined([_listed("Old Raider", "QB", 3)], [row], 2016)["Old Raider"].club == "OAK"
    assert _joined([_listed("Old Raider", "QB", 3)], [row], 2023)["Old Raider"].club == "LV"


def test_a_man_of_one_list_keeps_that_pick_in_the_other_scoring() -> None:
    found = _joined([_listed("Only Here", "TE", 7)], [_row("o", "Only Here", "TE", 1, targets=1)])
    assert found["Only Here"].picks == {"ppr": (7.0, 2.0), "std": (7.0, 2.0)}


def test_a_year_with_too_many_unknown_names_or_too_few_players_cant_be_opened() -> None:
    lost = [_listed(f"Nobody {chr(97 + n)}", "WR", 3) for n in range(data.MOST_MISSING + 1)]
    with pytest.raises(YearUnavailableError):
        _joined(lost, [])
    players, games = _crowd(100)
    with pytest.raises(YearUnavailableError):
        data.join(2023, {"ppr": players}, data.played_in(games))


class Sources:
    """The two sites, played from :func:`_crowd`."""

    def __init__(self, broken: frozenset[int] = frozenset()) -> None:
        self.broken = broken
        self.asked: list[str] = []
        self.read: list[int] = []

    def fetch(self, url: str) -> tuple[int, bytes]:
        self.asked.append(url)
        if any(f"year={y}&" in url for y in self.broken):
            return 503, b"busy"
        return 200, json.dumps({"status": "Success", "players": _crowd()[0]}).encode()

    def rows(self, number: int) -> list[dict[str, str]]:
        self.read.append(number)
        return _crowd()[1]

    def years(self, folder: Path | None = None, now: list[float] | None = None) -> Years:
        clock = now or [0.0]
        return Years(
            folder, fetch=self.fetch, rows=self.rows, pause=lambda _: None, clock=lambda: clock[0]
        )


def test_the_weekly_lines_are_read_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[int] = []
    folders: list[Path] = []

    class OneByOne:
        def __init__(self, folder: Path) -> None:
            folders.append(folder)

        def fetch(self, table: str, season: int) -> None:
            assert (table, season) == ("player_stats", 2023)

        def rows(self, table: str, season: int) -> Iterator[dict[str, str]]:
            for week in range(1, 5):
                given.append(week)
                yield {"week": str(week), "season_type": "POST" if week > 3 else "REG"}

    monkeypatch.setattr(data, "Cache", OneByOne)
    lines = data.weekly_rows(2023)
    assert next(lines)["week"] == "1"
    assert given == [1]
    assert folders[0].exists()
    assert [line["week"] for line in lines] == ["2", "3"]
    assert not folders[0].exists()


def test_a_year_is_read_once_and_kept_over_a_restart(tmp_path: Path) -> None:
    sources = Sources()
    first = sources.years(tmp_path / "past_year").get(2023)
    assert [url.split("/")[-1].split("?")[0] for url in sources.asked] == [
        "ppr",
        "half-ppr",
        "standard",
    ]
    assert sources.years(tmp_path / "past_year").get(2023) == first
    assert sources.read == [2023]
    # A damaged copy is read again.
    kept = next((tmp_path / "past_year").iterdir())
    kept.write_bytes(b"junk")
    assert sources.years(tmp_path / "past_year").get(2023) == first
    assert sources.read == [2023, 2023]


def test_half_a_point_a_catch_is_not_asked_for_before_2018() -> None:
    sources = Sources()
    assert set(sources.years().get(2017).men[0].picks) == {"ppr", "std"}
    assert not any("half" in url for url in sources.asked)


def test_a_year_that_failed_is_tried_again_after_two_minutes() -> None:
    now = [0.0]
    sources = Sources(frozenset({2017}))
    years = sources.years(now=now)
    for _ in range(3):
        with pytest.raises(YearUnavailableError):
            years.get(2017)
    assert len(sources.asked) == 1
    sources.broken = frozenset()
    now[0] = data.RETRY_SECONDS + 1
    assert years.get(2017).year == 2017


# ------------------------------------------------------------------------- the routes


@pytest.fixture
def api() -> Iterator[TestClient]:
    app = create_app(Settings(environment="test"))
    with TestClient(app, client=("127.0.0.1", 5000)) as client:
        app.state.past_years.years = Sources(frozenset({2017})).years()
        yield client


def _played(board: Mapping[str, Any]) -> list[str]:
    """Picks the board allows, taken from the end of the list nobody else reaches."""
    return [p["id"] for p in board["players"][::-1][: play.ROUNDS]]


URL = "/api/v1/past-year"


def test_the_board_holds_no_points_and_the_season_comes_after_the_draft(api: TestClient) -> None:
    board = api.get(URL, params={"year": 2023, "teams": 8, "seat": 3}).json()
    assert (board["year"], board["teams"], board["seat"]) == (2023, 8, 3)
    assert set(board["players"][0]) == {"id", "name", "position", "club", "bye", "pick", "face"}
    assert sorted(board["room"]) == list(range(len(board["players"])))
    again = api.get(URL, params={"year": 2023, "teams": 8, "seat": 3, "seed": board["seed"]}).json()
    assert again == board
    body = {k: board[k] for k in ("seed", "year", "scoring", "teams", "seat")} | {
        "picks": _played(board)
    }
    season = api.post(f"{URL}/season", json=body).json()
    assert season["year"] == 2023
    assert len(season["weeks"]) == 16
    assert len(season["team"]) == play.ROUNDS
    assert season["order"][season["place"] - 1] == 3
    # Kept once, whatever is sent for the same draft later.
    assert api.post(f"{URL}/season", json=body).status_code == 200
    drafts = api.get(f"{URL}/drafts").json()["drafts"]
    assert [(d["year"], d["place"], d["teams"]) for d in drafts] == [(2023, season["place"], 8)]
    assert drafts[0]["wins"] + drafts[0]["losses"] + drafts[0]["ties"] == 14


def test_a_man_carries_sleepers_number_for_his_picture_where_there_is_one() -> None:
    men = list(year().men)
    men[0] = replace(men[0], id="00-0016919")
    listed, _ = past_year._lists(Year(2023, tuple(men)), setup_())
    assert {p.id: p.face for p in listed if p.face} == {"00-0016919": "120"}


def test_a_surprise_says_its_year_only_with_the_season(api: TestClient) -> None:
    seed = next(s for s in (f"seed{n:04}" for n in range(99)) if play.surprise(s, "ppr") == 2019)
    answer = api.get(URL, params={"seed": seed})
    board = answer.json()
    assert board["year"] is None
    assert "2019" not in answer.text
    body = {k: board[k] for k in ("seed", "year", "scoring", "teams", "seat")} | {
        "picks": _played(board)
    }
    assert api.post(f"{URL}/season", json=body).json()["year"] == 2019


def test_one_year_that_cant_be_read_leaves_the_others_open(api: TestClient) -> None:
    closed = api.get(URL, params={"year": 2017})
    assert (closed.status_code, closed.json()["detail"]) == (503, "2017 can't be opened just now.")
    assert api.get(URL, params={"year": 2018}).status_code == 200
    seed = next(s for s in (f"seed{n:04}" for n in range(99)) if play.surprise(s, "ppr") == 2017)
    secret = api.get(URL, params={"seed": seed})
    assert (secret.status_code, secret.json()["detail"]) == (
        503,
        "That year can't be opened just now.",
    )


@pytest.mark.parametrize(
    "asked",
    [
        {"year": 2026},
        {"year": 2014},
        {"teams": 9},
        {"teams": 8, "seat": 9},
        {"year": 2016, "scoring": "half"},
        {"seed": "UPPER CASE"},
    ],
)
def test_what_isnt_offered_is_refused(api: TestClient, asked: dict[str, Any]) -> None:
    assert api.get(URL, params=asked).status_code == 422


def test_a_draft_that_cant_have_been_is_refused_and_not_kept(api: TestClient) -> None:
    board = api.get(URL, params={"year": 2023}).json()
    body = {k: board[k] for k in ("seed", "year", "scoring", "teams", "seat")} | {
        "picks": ["x"] * 13
    }
    assert api.post(f"{URL}/season", json=body).status_code == 422
    assert api.get(f"{URL}/drafts").json() == {"drafts": []}


@pytest.mark.parametrize("key", [None, DataKey("k" * 40)])
def test_the_last_twenty_are_kept_newest_first_each_for_its_own_account(
    tmp_path: Path, key: DataKey | None
) -> None:
    store = PastDrafts(tmp_path / "past.sqlite3", key=key)
    for n in range(MAX_PER_ACCOUNT + 3):
        store.put("account:1", f"seed{n}", f"text {n}")
    store.put("account:2", "seed1", "theirs")
    assert store.everything("account:1")[0] == f"text {MAX_PER_ACCOUNT + 2}"
    assert store.count("account:1") == len(store.everything("account:1")) == MAX_PER_ACCOUNT
    assert store.delete_account("account:1") == MAX_PER_ACCOUNT
    assert store.everything("account:2") == ["theirs"]
    store.close()
    if key is not None:
        assert b"theirs" not in (tmp_path / "past.sqlite3").read_bytes()
        without_key = PastDrafts(tmp_path / "past.sqlite3")
        assert without_key.everything("account:2") == []
        without_key.close()
