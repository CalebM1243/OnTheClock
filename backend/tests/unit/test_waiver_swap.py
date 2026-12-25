"""The swap and player answers worked out on made-up teams (issue #1147)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, datetime

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.addable import Add
from ontheclock.waivers.live import LivePlayer, advise, prepare
from ontheclock.waivers.swap import (
    MAX_CHOICES,
    Context,
    PlayerAmbiguousError,
    PlayerNotFoundError,
    find,
    look,
    swap,
)

POSITIONS = {"q": Position.QB, "r": Position.RB, "w": Position.WR, "t": Position.TE}
LINEUP = ["QB", "RB", "RB", "WR", "FLEX", "BN", "BN"]
NOW = datetime(2026, 12, 20, tzinfo=UTC)


def _player(
    pid: str, points: float, injury: str | None = None, name: str | None = None
) -> LivePlayer:
    """``pid`` starts with the letter of his position; ``points`` is this week's and each
    later week's."""
    return LivePlayer(
        pid, name or f"Player {pid}", POSITIONS.get(pid[0]), "KC", injury, points, points
    )


def _context(
    roster: list[str],
    free: Collection[str] = (),
    others: Mapping[str, str] | None = None,
    *,
    points: Mapping[str, float] | None = None,
    injuries: Mapping[str, str] | None = None,
    reserve: Collection[str] = (),
    lineup: list[str] | None = None,
    **kwargs: object,
) -> Context:
    """A team and its league: ``roster`` and ``reserve`` are ours, ``others`` maps rivals'
    players to a team name, ``free`` are on the wire. Points default to 10."""
    ids = [*roster, *free, *others, *reserve] if others else [*roster, *free, *reserve]
    players = {p: _player(p, (points or {}).get(p, 10.0), (injuries or {}).get(p)) for p in ids}
    taken = frozenset({*roster, *reserve, *(others or {})})
    prep = prepare(
        week=11,
        roster_positions=lineup or LINEUP,
        roster=roster,
        rostered=taken,
        players=players,
        budget_left=None,
        season_end=14,
        **kwargs,  # type: ignore[arg-type]
    )
    return Context(
        view=prep.view,
        players=prep.players,
        mine=frozenset({*roster, *reserve}),
        reserve=frozenset(reserve),
        owners=dict(others or {}),
        addable=prep.addable,
        helper=prep.helper,
        bench_locked=prep.bench_locked,
        claims=prep.ahead,
        keep=kwargs.get("keep", frozenset()),  # type: ignore[arg-type]
        week_source="a",
        later_source="b",
        read_at=NOW,
    )


def _full() -> Context:
    """Seven players for seven spots; one free RB who beats the worst of them."""
    roster = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
    points = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 2.0, "w1": 12.0, "w2": 11.0,
              "rfree": 16.0, "wfree": 13.0}  # fmt: skip
    return _context(roster, ["rfree", "wfree"], {"rrival": "The Rivals"}, points=points)


def test_a_swap_is_priced_as_the_page_prices_a_move() -> None:
    ctx = _full()
    helper = ctx.helper
    assert helper is not None
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    after = (set(ctx.view.roster) | {"rfree"}) - {"r3"}
    assert answer.gain == pytest.approx(
        helper.roster_value(ctx.view, after) - helper.roster_value(ctx.view, ctx.view.roster)
    )
    assert answer.allowed
    assert answer.reasons == ()
    assert (answer.week, answer.weeks, answer.basis) == (11, 4, "helper")
    assert answer.floor == helper.floor(ctx.view, "rfree")
    assert answer.gain is not None
    assert answer.floor is not None
    assert answer.clears_floor is (answer.gain >= answer.floor)
    assert answer.free
    assert answer.owner is None


def test_this_weeks_part_of_the_gain_is_that_weeks_alone() -> None:
    ctx = _full()
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    # rfree (16) starts and r2 (14) moves to the FLEX spot over w2 (11): 5 points this week
    assert answer.gain_this_week == pytest.approx(5.0)
    assert answer.gain is not None
    assert answer.gain_this_week is not None
    assert answer.gain > answer.gain_this_week


def test_the_best_drop_is_the_pages_own_and_is_used_when_none_is_given() -> None:
    ctx = _full()
    helper = ctx.helper
    assert helper is not None
    gain, drop = helper.add_value(ctx.view, "rfree")
    answer = swap(ctx, ctx.players["rfree"])
    assert drop is not None
    assert answer.drop is not None
    assert answer.drop.player_id == drop
    assert answer.drop_chosen
    assert answer.gain == pytest.approx(gain)
    assert answer.best_drop == answer.drop
    assert answer.best_drop_gain == pytest.approx(gain)
    asked = swap(ctx, ctx.players["rfree"], ctx.players["r2"])
    assert not asked.drop_chosen
    assert asked.best_drop is not None
    assert asked.best_drop.player_id == drop
    assert asked.gain is not None
    assert asked.gain < gain


def test_an_open_roster_spot_needs_no_drop() -> None:
    ctx = _context(["q1", "r1", "r2", "w1", "w2"], ["rfree"], points={"rfree": 20.0})
    answer = swap(ctx, ctx.players["rfree"])
    assert answer.allowed
    assert answer.drop is None
    assert not answer.drop_chosen
    assert answer.best_drop is None
    assert answer.gain is not None
    assert answer.gain > 0
    # a drop is still allowed, and the answer says it wasn't needed
    asked = swap(ctx, ctx.players["rfree"], ctx.players["w2"])
    assert asked.allowed
    assert any("open roster spot" in n for n in asked.notes)


def test_a_player_on_another_team_cannot_be_added() -> None:
    ctx = _full()
    answer = swap(ctx, ctx.players["rrival"], ctx.players["r3"])
    assert not answer.allowed
    assert answer.reasons == ("Player rrival is on The Rivals, so he can't be added.",)
    assert (answer.free, answer.owner, answer.gain) == (False, "The Rivals", None)


def test_one_of_my_own_players_cannot_be_added() -> None:
    ctx = _context(["q1", "r1"], reserve=["r9"], injuries={"r9": "IR"})
    own = swap(ctx, ctx.players["r1"])
    assert own.reasons == ("Player r1 is already on your team.",)
    parked = swap(ctx, ctx.players["r9"])
    assert parked.reasons == ("Player r9 is already on your team in an IR slot.",)
    assert own.gain is None
    assert not own.allowed


def test_the_player_to_drop_must_be_mine_and_not_the_player_added() -> None:
    ctx = _full()
    not_mine = swap(ctx, ctx.players["rfree"], ctx.players["wfree"])
    assert not_mine.reasons == ("Player wfree is not on your team.",)
    same = swap(ctx, ctx.players["r1"], ctx.players["r1"])
    assert not same.allowed


def test_a_locked_starter_cannot_be_dropped() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "r3", "w1", "w2"],
        ["rfree"],
        points={"rfree": 20.0},
        locked={"r1": RosterSlot.RB},
        started=frozenset({"r1"}),
    )
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r1"])
    assert not answer.allowed
    assert answer.reasons == ("Player r1 is a starter whose game has started: he is locked.",)
    assert answer.gain is not None  # still priced, so the question is answered


def test_a_frozen_roster_spot_cannot_be_dropped() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "r3", "w1", "w2"],
        ["rfree"],
        frozen=frozenset({"r3"}),
    )
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert answer.reasons == ("Player r3's roster spot is locked now (his game has started).",)
    # and the page's own drop is never him
    chosen = swap(ctx, ctx.players["rfree"])
    assert chosen.drop is None or chosen.drop.player_id != "r3"


def test_a_player_in_an_ir_slot_is_no_drop() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "w1", "w2"], ["rfree"], reserve=["r9"], injuries={"r9": "IR"}
    )
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r9"])
    assert not answer.allowed
    assert "IR slot" in answer.reasons[0]


def test_a_full_roster_with_an_open_ir_slot_makes_room_there() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "r3", "w1", "w2"],
        ["rfree"],
        points={"rfree": 20.0, "r3": 0.0},
        injuries={"r3": "IR"},
        stash=["r3"],
        open_ir=1,
    )
    answer = swap(ctx, ctx.players["rfree"])
    assert answer.allowed
    assert answer.drop is None
    assert answer.to_ir is not None
    assert answer.to_ir.player_id == "r3"


def test_a_position_limit_is_a_reason_not_a_gain() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "r3", "w1", "w2"],
        ["rfree"],
        points={"rfree": 20.0},
        position_limits={Position.RB: 3},
    )
    over = swap(ctx, ctx.players["rfree"], ctx.players["w2"])
    assert not over.allowed
    assert over.over_limit == 3
    assert over.reasons == (
        "Your league lets a team hold at most 3 RB players, and that would make one more.",
    )
    fine = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert fine.allowed
    assert fine.over_limit is None


def test_a_player_we_cannot_value_is_never_a_drop_where_defenders_start() -> None:
    lineup = [*LINEUP, "DL"]
    ctx = _context(
        ["q1", "r1", "r2", "w1", "w2", "x1", "x2", "x3"],
        ["rfree"],
        lineup=lineup,
    )
    answer = swap(ctx, ctx.players["rfree"], ctx.players["x1"])
    assert not answer.allowed
    assert "can't value" in answer.reasons[0]
    nobody = _context(["x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8"], ["rfree"], lineup=lineup)
    assert "nobody on it can be dropped" in swap(nobody, nobody.players["rfree"]).reasons[0]


def test_a_player_with_no_position_cannot_be_valued() -> None:
    ctx = _context(["q1"], ["x9"])
    answer = swap(ctx, ctx.players["x9"])
    assert not answer.allowed
    assert "no position" in answer.reasons[0]


def test_a_team_that_is_out_gets_that_and_nothing_else() -> None:
    ctx = _full()
    out = Context(**{**vars(ctx), "out": "Your team has been knocked out."})
    answer = swap(out, out.players["rfree"], out.players["r3"])
    assert answer.reasons == ("Your team has been knocked out.",)
    assert answer.gain is None


@pytest.mark.parametrize(
    ("state", "note"),
    [(Add.CLAIM, "waivers"), (Add.NO, "daily waivers lock")],
)
def test_how_he_can_be_added_comes_with_the_answer(state: Add, note: str) -> None:
    ctx = _full()
    ctx = Context(**{**vars(ctx), "addable": {"rfree": state}})
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert answer.allowed
    assert answer.addable is state
    assert any(note in n for n in answer.notes)


def test_a_league_valued_by_the_guillotine_rule_sums_the_weeks_left() -> None:
    ctx = _full()
    ctx = Context(**{**vars(ctx), "helper": None})
    answer = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert answer.basis == "guillotine"
    assert answer.floor is None
    assert answer.clears_floor is None
    assert answer.weeks == 4  # 11..14
    # 5 points this week, and 92% of that in each of the three after (the chance to play)
    assert answer.gain == pytest.approx(5.0 + 3 * 5.0 * 0.92)
    assert answer.gain_this_week == pytest.approx(5.0)
    full = swap(ctx, ctx.players["rfree"])
    assert full.drop is not None
    assert full.drop_chosen


# --------------------------------------------------------------------- player


def test_one_player_looked_at() -> None:
    ctx = _full()
    mine = look(ctx, ctx.players["r1"])
    assert (mine.status, mine.owner, mine.addable) == ("yours", None, None)
    assert [w for w, _ in mine.weeks] == [11, 12, 13, 14]
    assert [p for _, p in mine.weeks] == pytest.approx([15.0, *[15.0 * 0.92] * 3])
    assert mine.sources == ("a", "b")
    wire = look(ctx, ctx.players["rfree"])
    assert (wire.status, wire.owner) == ("free", None)
    rival = look(ctx, ctx.players["rrival"])
    assert (rival.status, rival.owner) == ("taken", "The Rivals")


def test_a_player_who_is_out_is_worth_nothing_this_week_and_less_later() -> None:
    ctx = _context(["q1", "r1"], injuries={"r1": "Out"}, points={"r1": 14.0})
    seen = look(ctx, ctx.players["r1"])
    assert seen.weeks[0] == (11, 0.0)
    assert 0.0 < seen.weeks[1][1] < 14.0
    assert seen.chance == 0.0


def test_a_player_in_an_ir_slot_is_marked() -> None:
    ctx = _context(["q1"], reserve=["r9"], injuries={"r9": "IR"})
    assert look(ctx, ctx.players["r9"]).in_reserve is True


# ----------------------------------------------------------------------- names


def _named(*names: str) -> dict[str, LivePlayer]:
    return {f"p{i}": _player(f"r{i}", float(10 - i), name=n) for i, n in enumerate(names, start=1)}


def test_a_player_is_found_by_id_or_name() -> None:
    players = _named("Justin Jefferson", "Ja'Marr Chase", "Amon-Ra St. Brown")
    assert find(players, "p1").name == "Justin Jefferson"
    assert find(players, "  justin   JEFFERSON ").name == "Justin Jefferson"
    assert find(players, "Jefferson").name == "Justin Jefferson"
    assert find(players, "ja'marr chase").name == "Ja'Marr Chase"
    assert find(players, "amon ra st brown").name == "Amon-Ra St. Brown"


def test_a_name_that_fits_two_players_lists_both_likeliest_first() -> None:
    players = _named("Sam Smith", "Sue Smith", "Walt Jones")
    with pytest.raises(PlayerAmbiguousError) as caught:
        find(players, "smith")
    assert [p.name for p in caught.value.choices] == ["Sam Smith", "Sue Smith"]
    assert find(players, "Sue Smith").name == "Sue Smith"  # the whole name settles it


def test_the_same_name_twice_is_still_two_players() -> None:
    players = _named("Mike Williams", "Mike Williams")
    with pytest.raises(PlayerAmbiguousError) as caught:
        find(players, "mike williams")
    assert len(caught.value.choices) == 2
    assert find(players, "p2") is players["p2"]


def test_only_a_few_choices_are_listed() -> None:
    players = _named(*[f"Alex Number{i}" for i in range(20)])
    with pytest.raises(PlayerAmbiguousError) as caught:
        find(players, "alex")
    assert len(caught.value.choices) == MAX_CHOICES


@pytest.mark.parametrize("query", ["", "   ", "nobody", "!!!", "x" * 81, "Justin Chase"])
def test_a_name_that_fits_nobody(query: str) -> None:
    with pytest.raises(PlayerNotFoundError):
        find(_named("Justin Jefferson", "Ja'Marr Chase"), query)


def _locked_bench() -> Context:
    """r3, the worst player, played Thursday and his bench spot is locked until the games
    are over; the free RB can only be claimed (it runs after them)."""
    roster = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
    points = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 0.5, "w1": 12.0, "w2": 11.0,
              "rfree": 16.0, "wfree": 13.0}  # fmt: skip
    return _context(
        roster,
        ["rfree", "wfree"],
        points=points,
        frozen=frozenset({"r3"}),
        bench_locked=frozenset({"r3"}),
        started=frozenset({"r3"}),
        addable={"rfree": Add.CLAIM, "wfree": Add.NOW},
        add_now_first=True,
    )


def test_a_claim_may_drop_a_bench_player_whose_spot_is_locked_as_the_page_does() -> None:
    ctx = _locked_bench()
    claim = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert claim.reasons == ()
    assert claim.allowed
    # ... and with no drop named, the page's own drop is the locked one
    chosen = swap(ctx, ctx.players["rfree"])
    assert chosen.drop is not None
    assert chosen.drop.player_id == "r3"
    # an add that can be made now still can't take that spot
    now = swap(ctx, ctx.players["wfree"], ctx.players["r3"])
    assert not now.allowed
    assert "locked" in now.reasons[0]


def test_the_locked_drop_is_the_one_the_waiver_page_moves_with() -> None:
    ctx = _locked_bench()
    advice = advise(
        week=11,
        roster_positions=LINEUP,
        roster=sorted(ctx.view.roster),
        rostered=frozenset(ctx.view.roster),
        players=ctx.players,
        budget_left=None,
        projections_at=None,
        season_end=14,
        started=frozenset({"r3"}),
        frozen=frozenset({"r3"}),
        bench_locked=frozenset({"r3"}),
        addable={"rfree": Add.CLAIM, "wfree": Add.NOW},
        add_now_first=True,
    )
    page = next(m for m in advice.moves if m.add.player_id == "rfree")
    assert page.drop is not None
    assert page.drop.player_id == "r3"
    answer = swap(ctx, ctx.players["rfree"], page.drop)
    assert answer.allowed
    assert answer.gain == pytest.approx(page.gain)


def test_a_player_worth_keeping_is_refused_with_that_reason() -> None:
    roster = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
    points = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 0.5, "w1": 12.0, "w2": 11.0,
              "rfree": 16.0}  # fmt: skip
    ctx = _context(roster, ["rfree"], points=points, keep=frozenset({"r3"}))
    refused = swap(ctx, ctx.players["rfree"], ctx.players["r3"])
    assert not refused.allowed
    assert "worth keeping" in refused.reasons[0]
    assert "game has started" not in refused.reasons[0]
    chosen = swap(ctx, ctx.players["rfree"])
    assert chosen.drop is not None
    assert chosen.drop.player_id != "r3"
