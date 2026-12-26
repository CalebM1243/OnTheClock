"""A Yahoo league's playoffs (#1509): the bracket is made from its seeds and games, and a
team with a week off keeps its points. Each case is the same made-up league on both sites,
through the whole server, and Yahoo must get what Sleeper gets.

How Yahoo marks playoff games and seeds is read from its documentation (to confirm, #1392)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest

from ontheclock.adapters.no_bracket import BracketNotSharedError
from ontheclock.adapters.yahoo import playoffs as yahoo_bracket
from ontheclock.adapters.yahoo.season_api import YahooPayloadError
from ontheclock.backtest.season import bracket_order
from ontheclock.powerrank.espn import weeks_from_espn
from ontheclock.powerrank.service import weeks_from_sleeper
from ontheclock.transactions.espn import EspnHistorySnapshot
from tests.sleeper_live import fake_leagues as twin
from tests.yahoo_season import fake_yahoo
from tests.yahoo_season.app import YAHOO, bearer, connect, made_up_world, make_account, settings
from tests.yahoo_season.fake_yahoo import LEAGUE_IDS, FakeYahoo

ME = twin.user_id(1)
AFTER = 18
"""A "week" after the season: the league is complete."""


@dataclass(frozen=True)
class Case:
    teams: int
    week: int
    start: int = 15
    two_week_final: bool = False
    reseed: bool = False
    weird: bool = False
    """The league's first round doesn't follow the seeds (1 plays 2, 3 plays 4)."""

    @property
    def rounds(self) -> int:
        return {4: 2, 6: 3, 8: 3}[self.teams]

    def weeks_of(self, round_: int) -> range:
        long = self.two_week_final and round_ == self.rounds - 1
        return range(self.start + round_, self.start + round_ + (2 if long else 1))


def seeded(start: int) -> list[int]:
    """Roster ids, best first, on the regular season (the weeks before ``start``)."""

    def record(team: int) -> tuple[int, float]:
        weeks = range(1, start)
        wins = sum(twin._score(team, w) > twin._score(twin._opponent(team, w), w) for w in weeks)
        return wins, round(sum(twin._score(team, w) for w in weeks), 2)

    return [t + 1 for t in sorted(range(twin.TEAMS), key=record, reverse=True)]


@dataclass
class Game:
    round: int
    number: int
    teams: list[int | None]
    feeds: list[int | None] = field(default_factory=lambda: [None, None])
    winner: int | None = None


def bracket(case: Case) -> list[Game]:
    """The league's bracket as it stands, worked out apart from the code under test."""
    seeds = seeded(case.start)
    rank = {team: i for i, team in enumerate(seeds)}
    order = bracket_order(1 << case.rounds)
    if case.weird:
        order = [0, 1, 2, 3]
    # (team or None, the game it comes from or None)
    sides: list[tuple[int | None, int | None] | None] = [
        (seeds[s], None) if s < case.teams else None for s in order
    ]
    games: list[Game] = []
    for round_ in range(case.rounds):
        coming = [s for s in sides if s is not None]
        if case.reseed and round_ and all(s[0] is not None for s in coming):
            coming.sort(key=lambda s: rank[s[0]])  # type: ignore[index]
            pairs = [(coming[i], coming[-1 - i]) for i in range(len(coming) // 2)]
        else:
            pairs = list(zip(sides[::2], sides[1::2], strict=True))  # type: ignore[arg-type]
        ahead: list[tuple[int | None, int | None] | None] = []
        for a, b in pairs:
            if a is None or b is None:
                ahead.append(a or b)
                continue
            game = Game(round_, len(games) + 1, [a[0], b[0]], [a[1], b[1]])
            span = case.weeks_of(round_)
            if span.stop <= case.week and a[0] is not None and b[0] is not None:
                total = {t: sum(twin._score(t - 1, w) for w in span) for t in (a[0], b[0])}
                game.winner = max(total, key=lambda t: (total[t], -rank[t]))
            games.append(game)
            ahead.append((game.winner, game.number))
        sides = ahead
    return games


def sleeper_bracket(case: Case) -> list[dict[str, Any]]:
    games = bracket(case)
    out = []
    for game in games:
        entry: dict[str, Any] = {"r": game.round + 1, "m": game.number}
        for key, team, feed in zip(("t1", "t2"), game.teams, game.feeds, strict=True):
            entry[key] = team
            if feed is not None:
                entry[f"{key}_from"] = {"w": feed}
        if game.winner is not None:
            entry["w"] = game.winner
            entry["l"] = next(t for t in game.teams if t != game.winner)
        out.append(entry)
    out[-1]["p"] = 1
    return out


class PlayoffYahoo(FakeYahoo):
    """``seeds``/``marks``: whether Yahoo sends the playoff seeds and game marks.
    ``broken``: paths holding this text fail."""

    def __init__(self, case: Case) -> None:
        super().__init__()
        self.case = case
        self.seeds = True
        self.marks = True
        self.broken = ""

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.broken and self.broken in request.url.path:
            self.calls.append(request.url.path.split("/fantasy/v2", 1)[-1])
            return httpx.Response(500)
        return super().handle(request)

    def answer(self, path: str) -> dict[str, Any] | None:
        found = super().answer(path)
        if found and "league" in found and self.case.week >= AFTER:
            found["league"][0] |= {"is_finished": 1, "current_week": "17"}
        return found

    def part(self, key: str, rest: str) -> dict[str, Any] | None:
        case = self.case
        found = super().part(key, rest)
        if rest == "settings" and found:
            found["settings"][0] |= {
                "playoff_start_week": str(case.start),
                "num_playoff_teams": str(case.teams),
                "uses_playoff_reseeding": int(case.reseed),
                "has_multiweek_championship": int(case.two_week_final),
            }
        if rest == "standings" and found and self.seeds:
            seeds = seeded(case.start)
            teams = found["standings"][0]["teams"]
            for i in range(twin.TEAMS):
                teams[str(i)]["team"][2]["team_standings"]["playoff_seed"] = str(
                    seeds.index(i + 1) + 1
                )
        if rest.startswith("teams/roster;week="):
            week = int(rest.split("=")[1].split("/")[0])
            if case.start <= week < case.week:
                _score_on_the_first_starter(found, week)
        return found


def _score_on_the_first_starter(found: Any, week: int) -> None:
    """So the starters' points of a playoff week add up to the team's score."""
    for i in range(twin.TEAMS):
        roster = found["teams"][str(i)]["team"][1]["roster"]["0"]["players"]
        for j in range(roster["count"]):
            player = roster[str(j)]["player"]
            total = twin._score(i, week) if j == 0 else 0.0
            if player[1]["selected_position"][1]["position"] == "BN":
                total = 50.0  # the bench never counts
            player[-1]["player_points"]["total"] = f"{total:.2f}"


def scoreboard(yahoo: PlayoffYahoo, key: str, week: int) -> dict[str, Any]:
    """Yahoo's scoreboard: only teams that have a game, title games and consolation."""
    case = yahoo.case
    if week < case.start:
        # The made-up season has games past week 14 when the playoffs start later.
        return fake_yahoo_scoreboard(key, week, until=case.start)
    games = bracket(case)
    round_ = min(week - case.start, case.rounds - 1)
    pairs: list[tuple[list[int | None], int]] = [
        ([t for t in g.teams if t is not None], 0)
        for g in games
        if g.round == round_ and week <= case.week and None not in g.teams
    ]
    lost = [t for g in games if g.round < round_ and g.winner for t in g.teams if t != g.winner]
    out = seeded(case.start)[case.teams :] + lost
    if week <= case.week:
        pairs += [(out[i : i + 2], 1) for i in range(0, len(out) - 1, 2)]
    matchups = {}
    for i, (playing, consolation) in enumerate(pairs):
        teams = [t for t in playing if t is not None]
        scores = [twin._score(t - 1, week) if week < case.week else 0 for t in teams]
        sides = {
            str(j): {
                "team": [
                    fake_yahoo.team_head(key, t - 1),
                    {"team_points": {"total": f"{score:.2f}"}},
                ]
            }
            for j, (t, score) in enumerate(zip(teams, scores, strict=True))
        }
        matchup: dict[str, Any] = {"week": str(week), "0": {"teams": {**sides, "count": 2}}}
        if yahoo.marks:
            matchup |= {"is_playoffs": "1", "is_consolation": str(consolation)}
        matchups[str(i)] = {"matchup": matchup}
    listed = {**matchups, "count": len(matchups)} if matchups else []
    return {"week": str(week), "0": {"matchups": listed}}


fake_yahoo_scoreboard = fake_yahoo.scoreboard


@dataclass
class World:
    yahoo: PlayoffYahoo
    api: Any
    key: str

    def get(self, route: str) -> Any:
        answer = self.api.get(f"{YAHOO}/leagues/{LEAGUE_IDS[0]}/{route}", headers=bearer(self.key))
        assert answer.status_code == 200, answer.text
        return answer.json()

    def sleeper(self, route: str) -> Any:
        path = f"/api/v1/sleeper/leagues/{twin.LEAGUES[0]}/{route.replace('=me', f'={ME}')}"
        answer = self.api.get(path, headers=bearer(self.key))
        assert answer.status_code == 200, answer.text
        return answer.json()


@contextmanager
def playoffs(case: Case, folder: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    week = case.week
    for module in (twin, fake_yahoo):
        monkeypatch.setattr(module, "WEEK", week)
    plain_league, plain_answer = twin.league, twin.answer

    def league(league_id: str) -> dict[str, Any]:
        found = plain_league(league_id)
        found["settings"] |= {
            "playoff_week_start": case.start,
            "playoff_teams": case.teams,
            "playoff_round_type": int(case.two_week_final),
            "playoff_seed_type": int(case.reseed),
        }
        if week >= AFTER:
            found["status"] = "complete"
            found["settings"] |= {"last_scored_leg": 17, "leg": 17}
        return found

    def answer(path: str) -> Any:
        if path == f"/league/{twin.LEAGUES[0]}/winners_bracket":
            return sleeper_bracket(case)
        if path == "/state/nfl" and week >= AFTER:
            return {"season": twin.SEASON, "season_type": "post", "week": 1, "leg": 1}
        return plain_answer(path)

    monkeypatch.setattr(twin, "league", league)
    monkeypatch.setattr(twin, "answer", answer)
    yahoo = PlayoffYahoo(case)
    monkeypatch.setattr(fake_yahoo, "scoreboard", lambda key, w: scoreboard(yahoo, key, w))
    _, key = make_account(folder, "jake")
    with made_up_world(yahoo, settings(folder)) as (_, api):
        connect(api, key)
        yahoo.calls.clear()
        yield World(yahoo, api, key)


def _odds(answer: Any) -> Any:
    """``answer`` without the times it was read at, and without the last bits of a chance
    (games listed in another order add up in another order)."""
    if isinstance(answer, dict):
        return {k: _odds(v) for k, v in answer.items() if k != "readAt"}
    if isinstance(answer, float):
        return round(answer, 9)
    return [_odds(v) for v in answer] if isinstance(answer, list) else answer


CASES = [
    Case(4, 15),
    Case(4, 16),
    Case(4, 17),
    Case(4, 16, start=16),
    Case(4, 17, start=16),
    Case(4, 17, two_week_final=True),
    Case(6, 15),
    Case(6, 16),
    Case(6, 17),
    Case(6, 15, reseed=True),
    Case(6, 16, reseed=True),
    Case(6, 17, reseed=True),
    Case(8, 15),
    Case(8, 16),
    Case(8, 17, reseed=True),
    Case(4, AFTER),
    Case(6, AFTER),
    Case(6, AFTER, reseed=True),
    Case(8, AFTER),
    Case(4, AFTER, start=16),
    Case(4, AFTER, two_week_final=True),
]


def _name(case: Case) -> str:
    return "-".join(str(v) for v in vars(case).values())


@pytest.mark.parametrize("case", CASES, ids=_name)
def test_the_odds_and_the_power_rankings_are_sleepers(
    case: Case, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with playoffs(case, tmp_path, monkeypatch) as world:
        ours, theirs = world.get("playoff-odds?user=me"), world.sleeper("playoff-odds?user=me")
        assert theirs["bracket"] is not None
        assert _odds(ours) == _odds(theirs)
        assert "rebuilt" not in str(ours)
        power, same = world.get("power?user=me"), world.sleeper("power?user=me")
        assert _odds(power) == _odds(same)
        if case.week >= AFTER:
            assert [t["state"] for t in theirs["bracket"]["teams"]].count("champion") == 1


def test_a_bracket_that_does_not_follow_the_seeds_is_yahoos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = Case(4, 15, weird=True)
    with playoffs(case, tmp_path, monkeypatch) as world:
        assert _odds(world.get("playoff-odds?user=me")) == _odds(
            world.sleeper("playoff-odds?user=me")
        )


def test_without_seeds_the_page_says_the_bracket_follows_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with playoffs(Case(4, 16), tmp_path, monkeypatch) as world:
        world.yahoo.seeds = False
        report = world.get("playoff-odds?user=me")["bracket"]
        assert report["note"].startswith(
            "Yahoo doesn't share the bracket, so this one follows the seeds."
        )
        assert "rebuilt from the seeds" not in report["caveats"]
        theirs = world.sleeper("playoff-odds?user=me")["bracket"]
        assert _odds(report["teams"]) == _odds(theirs["teams"])


def test_games_without_marks_are_still_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with playoffs(Case(6, 16), tmp_path, monkeypatch) as world:
        world.yahoo.marks = False
        assert _odds(world.get("playoff-odds?user=me")) == _odds(
            world.sleeper("playoff-odds?user=me")
        )


def test_a_scoreboard_that_fails_says_what_could_not_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with playoffs(Case(4, 15), tmp_path, monkeypatch) as world:
        world.yahoo.broken = "scoreboard;week=15"
        report = world.get("playoff-odds?user=me")["bracket"]
        assert "We couldn't read the lineups" in report["note"]


def test_a_week_off_whose_points_cannot_be_read_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with playoffs(Case(6, 16), tmp_path, monkeypatch) as world:
        world.yahoo.broken = "teams/roster;week=15"
        ours, theirs = world.get("power"), world.sleeper("power")
        games = {t["team"]: t["allPlayGames"] for t in ours["teams"]}
        every = {t["team"]: t["allPlayGames"] for t in theirs["teams"]}
        assert sorted(every[t] - games[t] for t in games)[-2:] == [7, 7]  # seeds 1 and 2


@pytest.mark.parametrize(("route", "rosters"), [("power", [15]), ("playoff-odds?user=me", [15])])
def test_what_week_16_costs_in_calls(
    route: str, rosters: list[int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A week's rosters are read only for a playoff week with a team missing, and each
    path once."""
    with playoffs(Case(6, 16), tmp_path, monkeypatch) as world:
        world.get(route)
        calls = world.yahoo.calls
        assert len(calls) == len(set(calls))
        boards = sorted(int(c.rsplit("=", 1)[1]) for c in calls if "scoreboard" in c)
        stats = sorted(int(c.rsplit("=", 1)[1]) for c in calls if "players/stats" in c)
        assert [w for w in stats if w < 16] == rosters
        assert boards == list(range(1, 16 if route == "power" else 17))


# ---------------------------------------------------------------- the bracket builder


def _team(number: int, seed: int | None = None) -> dict[str, Any]:
    standing = {} if seed is None else {"team_standings": {"playoff_seed": str(seed)}}
    return {"team_key": f"1.l.2.t.{number}", **standing}


def _game(a: tuple[int, float], b: tuple[int, float], **more: Any) -> dict[str, Any]:
    teams = [{**_team(t), "team_points": {"total": str(p)}} for t, p in (a, b)]
    return {"teams": teams, "is_playoffs": "1", "is_consolation": "0", **more}


FOUR = [_team(n, seed=n) for n in range(1, 5)]
FORMAT = yahoo_bracket.Format(15, 4, two_week_final=False, reseed=False, over_before=16)


def _first_round(
    *games: dict[str, Any], **changes: Any
) -> list[tuple[tuple[int, int], int | None]]:
    format_ = yahoo_bracket.Format(**{**vars(FORMAT), **changes})
    made = yahoo_bracket.bracket_of(FOUR, {15: games}, format_)
    return [((g["t1"], g["t2"]), g.get("w")) for g in made[:2]]


def test_yahoos_word_for_the_winner_beats_the_points() -> None:
    said = _game((1, 80), (4, 90), winner_team_key="1.l.2.t.1")
    assert _first_round(said)[0] == ((1, 4), 1)


def test_a_tie_goes_to_the_better_seed() -> None:
    assert _first_round(_game((4, 90), (1, 90)))[0][1] == 1


def test_a_round_still_being_played_has_no_winner() -> None:
    said = _game((1, 80), (4, 90), winner_team_key="1.l.2.t.4")
    assert _first_round(said, over_before=15)[0][1] is None


def test_consolation_and_other_games_are_not_title_games() -> None:
    """Yahoo's games that aren't for the title leave the pairs to the seeds."""
    other = _game((1, 1), (2, 2), is_consolation="1")
    regular = _game((3, 1), (4, 2), is_playoffs="0")
    assert [teams for teams, _ in _first_round(other, regular)] == [(1, 4), (2, 3)]


def test_a_game_yahoo_has_not_set_follows_the_seeds() -> None:
    assert [teams for teams, _ in _first_round(_game((1, 1), (3, 2)))] == [(1, 3), (2, 4)]


def test_more_games_than_the_round_has_is_not_read() -> None:
    teams = [_team(n, seed=n) for n in range(1, 7)]  # six teams: two games, two rest
    games = [_game((a, 1), (a + 1, 2)) for a in (1, 3, 5)]
    six = yahoo_bracket.Format(15, 6, False, False, 16)
    with pytest.raises(YahooPayloadError):
        yahoo_bracket.bracket_of(teams, {15: games}, six)


@pytest.mark.parametrize("seeds", [[1, 2, 3, None], [1, 2, 2, 4], [1, 2, 3, 9]])
def test_seeds_that_do_not_name_every_place_are_not_used(seeds: list[int | None]) -> None:
    teams = [_team(n + 1, seed=s) for n, s in enumerate(seeds)]
    with pytest.raises(BracketNotSharedError):
        yahoo_bracket.bracket_of(teams, {}, FORMAT)


# ---------------------------------------------- a week off on the other sites


def test_sleeper_and_espn_count_a_team_with_a_week_off() -> None:
    """Sleeper lists every roster each week, ESPN's history every team's lineup."""
    rows = [
        {"roster_id": t, "matchup_id": None if t == 3 else 1, "points": 90.0} for t in (1, 2, 3)
    ]
    assert set(weeks_from_sleeper({15: rows}, [], []).weekly[15]) == {1, 2, 3}
    snapshot = EspnHistorySnapshot.model_validate(
        {
            "season": 2026,
            "lineupSlotCounts": {"0": 1},
            "weeks": [
                {"week": 15, "teams": [
                    {"id": t, "players": [t], "starters": [t], "points": {str(t): 90.0}}
                    for t in (1, 2, 3)
                ]}
            ],
            "moves": [],
            "players": [],
            "teams": [],
            # Only teams 1 and 2 have a game in week 15.
            "bracket": [{"week": 15, "home": 1, "away": 2, "winner": "HOME"}],
        }
    )  # fmt: skip
    assert set(weeks_from_espn(snapshot).weekly[15]) == {1, 2, 3}
