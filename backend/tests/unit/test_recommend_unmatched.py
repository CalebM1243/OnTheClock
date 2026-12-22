"""ESPN picks with no Sleeper match (``espn:`` keys): while ESPN's room names them,
advice runs, so they must count for the players they are."""

from __future__ import annotations

from ontheclock.domain.enums import Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.taken import gone_keys, projected
from ontheclock.valuation.value import Adjusted, Baseline, adjust
from tests.factories import make_pick
from tests.unit.test_recommend_live import BASELINES, BY_SCORE, PLAIN, context_for, drafted


def surname(player_id: str) -> str:
    """A name of his own: names are compared without their digits."""
    key = player_id.removeprefix("sleeper:")
    return f"Sam {key[0]}{'abcd'[int(key[1]) - 1]}"


NAMED = [b.model_copy(update={"name": surname(b.player_id)}) for b in BASELINES]


def unmatched(number: int, name: str, position: Position, team: str | None = None) -> PlayerRef:
    return PlayerRef(
        platform_id=str(number),
        player_key=f"espn:{number}",
        name=name,
        position=position,
        nfl_team=team,
    )


def picked(context: DraftContext, *players: PlayerRef) -> DraftEngine:
    engine = DraftEngine(context)
    for pick_no, player in enumerate(players, start=1):
        engine.apply(PickMade(pick=make_pick(context, pick_no, player)))
    return engine


def test_my_unmatched_picks_count_at_their_own_projections() -> None:
    # Sleeper's list is down: every pick is a number with ESPN's name. m1 has picks
    # 1 and 4, so the first and fourth of these are mine.
    context = context_for()
    engine = picked(
        context,
        unmatched(1, surname("r1"), Position.RB),
        unmatched(2, surname("q1"), Position.QB),
        unmatched(3, surname("w1"), Position.WR),
    )
    blind = advise_draft(engine, "m1", NAMED, team=PLAIN, settings=BY_SCORE)
    seeing = advise_draft(
        drafted(context, "r1", "q1", "w1"), "m1", NAMED, team=PLAIN, settings=BY_SCORE
    )
    assert blind.advice.options == seeing.advice.options
    assert len(seeing.advice.options) == 9
    assert blind.advice.open_slots == seeing.advice.open_slots


def board(*rows: tuple[str, str, str]) -> dict[str, Adjusted]:
    baselines = [
        Baseline(player_id=key, name=name, position=Position.RB, points=100.0, nfl_team=team)
        for key, name, team in rows
    ]
    return adjust(baselines, [])[0]


def test_namesakes_nobody_can_tell_apart_are_not_guessed_at() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"), ("sleeper:2", "Sam Back", "MIA"))
    stranger = unmatched(7, "Sam Back", Position.RB, "BUF")
    assert projected(stranger, everyone, set()) is None
    # Either could be the man drafted, so neither is suggested.
    engine = picked(context_for(), stranger)
    assert gone_keys(engine, everyone) == {"espn:7", "sleeper:1", "sleeper:2"}


def test_a_namesake_already_drafted_under_his_own_id_is_not_counted_twice() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"), ("sleeper:2", "Sam Back", "MIA"))
    other = unmatched(7, "Sam Back", Position.RB)
    found = projected(other, everyone, {"sleeper:1"})
    assert found is everyone["sleeper:2"]


def test_only_an_espn_number_is_looked_up_by_name() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"))
    sleeper = PlayerRef(
        platform_id="9",
        player_key="sleeper:9",
        name="Sam Back",
        position=Position.RB,
        nfl_team=None,
    )
    assert projected(sleeper, everyone, set()) is None
