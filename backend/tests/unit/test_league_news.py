"""A made-up finished league and one week of news (#3046)."""

from __future__ import annotations

from datetime import date

from ontheclock import club_changes, depth_changes, injury_changes
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.domain.enums import Position
from ontheclock.league_news import Averages, Held, Saved, held_by, week_of_news

END = date(2027, 3, 20)


def _player(pid: str, club: str | None, position: Position = Position.RB) -> SleeperPlayer:
    return SleeperPlayer(pid, f"Player {pid}", position, club)


PLAYERS = {
    "trade": _player("trade", "KC"),
    "starter": _player("starter", "SF"),
    "hurt": _player("hurt", "DAL"),
    "adp": _player("adp", "NYJ"),
    "nobody": _player("nobody", "BUF"),
    "vet": _player("vet", "GB"),
    "kid": _player("kid", "GB"),
}
DRAFTED = {"trade": (2, 2), "starter": (1, 7), "hurt": (3, 4), "adp": (2, 9), "vet": (1, 3)}
ROSTERS = {1: ["starter", "vet"], 2: ["trade", "adp"], 3: ["hurt"]}


def _club(pid: str, before: str | None, after: str | None, day: str) -> club_changes.Change:
    return club_changes.Change(pid, f"Player {pid}", "RB", before, after, day)


def _depth(pid: str, before: int | None, after: int | None, day: str) -> depth_changes.Change:
    return depth_changes.Change(pid, f"Player {pid}", "RB", "SF", None, before, after, day)


def _hurt(pid: str, before: str | None, after: str | None, day: str) -> injury_changes.Change:
    return injury_changes.Change(pid, f"Player {pid}", "RB", before, after, day)


def _saved(**more: object) -> Saved:
    kept: dict[str, object] = {
        "clubs": [
            _club("trade", "NYJ", "KC", "2027-03-16"),
            _club("nobody", "A", "B", "2027-03-16"),
        ],
        "depth": [_depth("starter", 2, 1, "2027-03-09"), _depth("nobody", 2, 1, "2027-03-09")],
        "injuries": [
            _hurt("hurt", None, "IR", "2027-03-18"),
            _hurt("nobody", None, "IR", "2027-03-18"),
        ],
        "now": Averages(date(2027, 3, 18), {"adp": 40.0, "nobody": 10.0, "vet": 30.0}),
        "before": Averages(date(2027, 3, 11), {"adp": 55.0, "nobody": 90.0, "vet": 35.0}),
    }
    kept.update(more)
    return Saved(**kept)  # type: ignore[arg-type]


def _week(saved: Saved, mine: int | None = 1, end: date = END) -> list[str]:
    rows = week_of_news(
        saved, held_by(DRAFTED, ROSTERS), PLAYERS, end=end, mine=mine, round_size=12
    )
    return [f"{r.player_id}:{r.kind}:{r.held.team}:{r.held.round}" for r in rows]


def test_the_measure() -> None:
    """One trade, one new starter, one long injury, one average pick 15 places up; nothing
    about a player nobody had. Yours first, then early rounds."""
    assert _week(_saved()) == [
        "starter:starter:1:7",
        "trade:club:2:2",
        "hurt:hurt:3:4",
        "adp:rose:2:9",
    ]


def test_no_average_pick_number_is_given_out() -> None:
    """Sleeper's numbers: any signed-in account can ask about any league."""
    held = held_by(DRAFTED, ROSTERS)
    rows = week_of_news(_saved(), held, PLAYERS, end=END, mine=None, round_size=12)
    moved = [r for r in rows if r.kind in ("rose", "fell")]
    assert moved
    assert [(r.before, r.after) for r in moved] == [(None, None)] * len(moved)


def test_an_empty_week() -> None:
    assert _week(Saved()) == []
    assert _week(_saved(), end=date(2027, 6, 1)) == []


def test_there_and_back_is_no_move_and_a_free_agent_is_gone() -> None:
    there_and_back = [
        _club("trade", "NYJ", "KC", "2027-03-15"),
        _club("trade", "KC", "NYJ", "2027-03-17"),
    ]
    assert _week(Saved(clubs=there_and_back)) == []
    assert _week(Saved(clubs=[_club("trade", "KC", None, "2027-03-17")])) == ["trade:gone:2:2"]


def test_a_depth_change_counts_only_once_it_has_stood() -> None:
    undone = [_depth("starter", 2, 1, "2027-03-09"), _depth("starter", 1, 2, "2027-03-12")]
    assert _week(Saved(depth=undone)) == []
    assert _week(Saved(depth=[_depth("starter", 2, 1, "2027-03-18")])) == []
    assert _week(Saved(depth=[_depth("starter", 1, 3, "2027-03-09")])) == [
        "starter:not_starter:1:7"
    ]
    assert _week(Saved(depth=[_depth("starter", 3, 2, "2027-03-09")])) == []


def test_back_from_a_long_injury_but_not_a_one_game_word() -> None:
    assert _week(Saved(injuries=[_hurt("hurt", "IR", None, "2027-03-18")])) == ["hurt:back:3:4"]
    assert _week(Saved(injuries=[_hurt("hurt", None, "Questionable", "2027-03-18")])) == []


def test_an_old_copy_of_the_average_picks_says_nothing() -> None:
    old = Averages(date(2027, 3, 1), {"adp": 40.0})
    assert _week(Saved(now=old, before=Averages(date(2027, 2, 22), {"adp": 90.0}))) == []


def test_a_rookie_on_the_club_of_a_leagues_player() -> None:
    moved = [_club("kid", None, "GB", "2027-03-18")]
    rows = week_of_news(
        Saved(clubs=moved, rookies={"kid"}),
        held_by(DRAFTED, ROSTERS),
        PLAYERS,
        end=END,
        mine=1,
        round_size=12,
    )
    assert [(r.kind, r.beside, r.held.team) for r in rows] == [("rookie", "Player vet", 1)]
    assert _week(Saved(clubs=moved)) == []


def test_dropped_and_picked_up_twice_is_who_had_him_last() -> None:
    holders = held_by({"trade": (2, 2)}, {3: ["trade"]})
    assert holders["trade"] == Held(team=3, round=2, drafted_by=2)
    assert held_by({"trade": (2, 2)}, {})["trade"] == Held(team=2, round=2)
    assert held_by({}, {4: ["x"]})["x"] == Held(team=4, round=None)
