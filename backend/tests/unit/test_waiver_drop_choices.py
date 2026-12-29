"""Who else could go for a free player, on made-up teams: each line is the swap answer for
that drop, the page's own drop is marked, and those who can't go say why."""

from __future__ import annotations

from typing import Any

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.drop_choices import DropChoices, drop_choices
from ontheclock.waivers.swap import Context, swap
from tests.unit.test_waiver_swap import LINEUP, _context, _full, _locked_bench

ROSTER = ["q1", "q2", "r1", "r2", "r3", "w1", "w2"]
POINTS = {"q1": 20.0, "q2": 1.0, "r1": 15.0, "r2": 14.0, "r3": 2.0, "w1": 12.0, "w2": 11.0,
          "rfree": 16.0}  # fmt: skip


def _league(**kwargs: Any) -> Context:
    return _context(ROSTER, ["rfree"], {"rrival": "The Rivals"}, points=POINTS, **kwargs)


def _asked(ctx: Context, add: str = "rfree") -> DropChoices:
    return drop_choices(ctx, ctx.players[add])


def _same_as_swap(ctx: Context, add: str = "rfree") -> DropChoices:
    """Every line says what the swap answer says for that drop."""
    answer = _asked(ctx, add)
    for choice in answer.choices:
        one = swap(ctx, ctx.players[add], choice.player)
        name = choice.player.name
        assert (choice.reason is None) is one.allowed, name
        if one.allowed:
            assert choice.gain == pytest.approx(one.gain), name
        else:
            assert choice.gain is None, name
            assert choice.reason == one.reasons[0], name
        assert choice.pages is (one.best_drop == choice.player), name
    return answer


def _ids(answer: DropChoices) -> list[str]:
    return [choice.player.player_id for choice in answer.choices]


def test_every_player_of_the_roster_is_a_choice() -> None:
    answer = _same_as_swap(_league())
    assert sorted(_ids(answer)) == sorted(ROSTER)
    assert answer.reasons == ()
    assert (answer.week, answer.weeks) == (11, swap(_league(), _league().players["rfree"]).weeks)
    assert answer.add.player_id == "rfree"


def test_who_costs_least_to_drop_comes_first() -> None:
    answer = _asked(_league())
    gains = [choice.gain for choice in answer.choices]
    assert all(gain is not None for gain in gains)
    assert gains == sorted(gains, reverse=True)  # type: ignore[type-var]
    assert gains[0] > 0 > gains[-1]  # type: ignore[operator]


def test_the_pages_own_drop_is_marked_and_is_the_first() -> None:
    ctx = _league()
    answer = _asked(ctx)
    page = swap(ctx, ctx.players["rfree"])
    assert page.drop is not None
    marked = [choice for choice in answer.choices if choice.pages]
    assert [choice.player for choice in marked] == [page.drop]
    assert marked[0].gain == pytest.approx(page.gain)
    assert answer.choices[0].gain == pytest.approx(page.gain)


def test_among_equal_gains_the_pages_drop_is_first_then_names() -> None:
    points = {**POINTS, "q2": 0.0, "r3": 0.0, "w2": 0.0}
    ctx = _context(ROSTER, ["rfree"], points=points)
    answer = _same_as_swap(ctx)
    top = answer.choices[:3]
    assert top[0].gain == pytest.approx(top[1].gain) == pytest.approx(top[2].gain)
    assert top[0].pages
    rest = [choice.player.name for choice in top[1:]]
    assert rest == sorted(rest)
    assert not any(choice.pages for choice in answer.choices[1:])


def test_a_locked_starter_says_why_and_stands_last() -> None:
    ctx = _league(locked={"r1": RosterSlot.RB}, started=frozenset({"r1"}))
    answer = _same_as_swap(ctx)
    last = answer.choices[-1]
    assert last.player.player_id == "r1"
    assert last.gain is None
    assert last.reason == "Player r1 is a starter whose game has started: he is locked."
    assert all(choice.reason is None for choice in answer.choices[:-1])


def test_a_frozen_spot_and_a_player_worth_keeping_say_why() -> None:
    frozen = _same_as_swap(_league(frozen=frozenset({"r3"})))
    assert {c.player.player_id: c.reason for c in frozen.choices}["r3"] == (
        "Player r3's roster spot is locked now (his game has started)."
    )
    kept = _same_as_swap(_league(keep=frozenset({"r3"})))
    reason = {c.player.player_id: c.reason for c in kept.choices}["r3"]
    assert reason is not None
    assert "worth keeping" in reason


def test_a_position_limit_rules_out_the_drops_that_would_break_it() -> None:
    answer = _same_as_swap(_league(position_limits={Position.RB: 3}))
    by_id = {choice.player.player_id: choice for choice in answer.choices}
    assert by_id["w2"].reason == (
        "Your league lets a team hold at most 3 RB players, and that would make one more."
    )
    assert by_id["w2"].gain is None
    for back in ("r1", "r2", "r3"):
        assert by_id[back].reason is None
        assert by_id[back].gain is not None


def test_a_claim_may_drop_a_bench_player_whose_spot_is_locked() -> None:
    ctx = _locked_bench()
    claim = _same_as_swap(ctx, "rfree")
    assert {c.player.player_id: c.reason for c in claim.choices}["r3"] is None
    now = _same_as_swap(ctx, "wfree")
    assert {c.player.player_id: c.reason for c in now.choices}["r3"] is not None


def test_a_player_in_an_ir_slot_is_not_a_choice() -> None:
    ctx = _context(
        ["q1", "q2", "r1", "r2", "w1", "w2"], ["rfree"], reserve=["r9"], injuries={"r9": "IR"}
    )
    answer = _same_as_swap(ctx)
    assert "r9" not in _ids(answer)
    assert len(answer.choices) == 6


def test_a_player_we_cannot_value_says_so() -> None:
    ctx = _context(
        ["q1", "r1", "r2", "w1", "w2", "x1", "x2", "x3"], ["rfree"], lineup=[*LINEUP, "DL"]
    )
    answer = _same_as_swap(ctx)
    reason = {c.player.player_id: c.reason for c in answer.choices}["x1"]
    assert reason is not None
    assert "can't value" in reason


def test_an_open_spot_still_prices_each_drop() -> None:
    ctx = _context(ROSTER[:-1], ["rfree"], points=POINTS)
    answer = _same_as_swap(ctx)
    assert len(answer.choices) == 6


def test_a_league_valued_by_the_guillotine_rule() -> None:
    ctx = _full()
    ctx = Context(**{**vars(ctx), "helper": None})
    answer = _same_as_swap(ctx)
    assert answer.weeks == 4
    assert len(answer.choices) == 7


@pytest.mark.parametrize(
    ("add", "words"),
    [("rrival", "is on The Rivals"), ("q1", "already on your team")],
)
def test_a_player_who_cannot_be_added_has_no_choices(add: str, words: str) -> None:
    answer = _asked(_league(), add)
    assert answer.choices == ()
    assert len(answer.reasons) == 1
    assert words in answer.reasons[0]


def test_a_team_that_is_out_has_no_choices() -> None:
    ctx = _full()
    out = Context(**{**vars(ctx), "out": "Your team has been knocked out."})
    answer = _asked(out)
    assert answer.reasons == ("Your team has been knocked out.",)
    assert answer.choices == ()


def test_the_list_costs_one_page_drop_however_long_the_roster(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The costly part of a swap answer (the page's own drop) is worked out once."""
    ctx = _league()
    helper = ctx.helper
    assert helper is not None
    calls: list[str] = []
    add_value = type(helper).add_value

    def counted(self: object, view: object, add: str) -> object:
        calls.append(add)
        return add_value(self, view, add)  # type: ignore[arg-type]

    monkeypatch.setattr(type(helper), "add_value", counted)
    _asked(ctx)
    assert calls == ["rfree"]
