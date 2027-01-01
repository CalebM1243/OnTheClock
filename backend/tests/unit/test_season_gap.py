"""What each team could have started, by how its players came (issue #3049)."""

from __future__ import annotations

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.draft import DraftPick
from ontheclock.transactions.grade import Move, MoveKind, SeasonData, Side
from ontheclock.transactions.season_gap import GapTeam, gap_of

POSITIONS = {p: Position.RB for p in ("a", "b", "c", "d")}


def season(
    *, starters: dict[int, tuple[str, ...]], rosters: dict[int, tuple[str, ...]]
) -> SeasonData:
    """One week; each player scores his place in the alphabet times 10."""
    points = {"a": 10.0, "b": 20.0, "c": 30.0, "d": 40.0}
    return SeasonData(
        (RosterSlot.RB,),
        POSITIONS,
        {1: {t: frozenset(p) for t, p in rosters.items()}},
        {1: points},
        {},
        {1: {t: frozenset(p) for t, p in starters.items()}},
    )


def pick(team: int, player: str, *, keeper: bool = False) -> DraftPick:
    return DraftPick(pick_no=1, round=1, team=team, player=player, keeper=keeper)


def gap(
    data: SeasonData, draft: list[DraftPick], moves: list[Move] | None = None
) -> dict[int, GapTeam]:
    found = gap_of(
        data,
        moves or [],
        draft,
        last_week=14,
        dynasty=False,
        names={},
        about=lambda _: (None, None),
    )
    assert found is not None
    return {t.team: t for t in found}


def test_the_parts_add_up_to_the_difference_in_points_scored() -> None:
    data = season(starters={1: ("a",), 2: ("d",)}, rosters={1: ("a", "c"), 2: ("d",)})
    add = Move(MoveKind.FREE_AGENT, 1, (Side(1, frozenset("c"), frozenset()),))
    teams = gap(data, [pick(1, "a"), pick(2, "d")], [add])
    mine, champ = teams[1], teams[2]
    assert mine.started == 10.0
    assert mine.could == {"added": 30.0}
    assert champ.could == {"drafted": 40.0}
    # Draft, pickups, then what each left on its bench.
    could = (champ.could.get("drafted", 0.0) - mine.could.get("drafted", 0.0)) + (
        champ.could.get("added", 0.0) - mine.could.get("added", 0.0)
    )
    bench = (sum(mine.could.values()) - mine.started) - (sum(champ.could.values()) - champ.started)
    assert could + bench == champ.started - mine.started == 30.0


def test_a_move_nothing_explains_counts_as_picked_up_and_keepers_stand_alone() -> None:
    data = season(starters={1: ("a",), 2: ("b",)}, rosters={1: ("a", "c"), 2: ("b",)})
    teams = gap(data, [pick(1, "a"), pick(2, "b", keeper=True)])
    assert teams[1].could == {"added": 30.0}
    assert teams[1].best["added"].player_id == "c"
    assert teams[2].could == {"kept": 20.0}


def test_no_draft_means_no_card() -> None:
    data = season(starters={1: ("a",)}, rosters={1: ("a",)})
    assert (
        gap_of(data, [], [], last_week=14, dynasty=False, names={}, about=lambda _: (None, None))
        is None
    )
