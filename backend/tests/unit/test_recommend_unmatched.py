"""ESPN picks with no Sleeper match (``espn:`` keys): while ESPN's room names them,
advice runs, so they must count for the players they are."""

from __future__ import annotations

from ontheclock.domain.enums import DraftType, Position
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, PlayerRef
from ontheclock.engine import DraftEngine
from ontheclock.recommend.auction import advise_auction
from ontheclock.recommend.live import advise_draft
from ontheclock.recommend.taken import found_by_name, gone_keys
from ontheclock.report.build import report_draft
from ontheclock.valuation.value import Adjusted, Baseline, adjust
from tests.factories import make_context, make_pick, make_player
from tests.unit.test_recommend_auction import ADP as AUCTION_ADP
from tests.unit.test_recommend_auction import BASELINES as AUCTION_BASELINES
from tests.unit.test_recommend_auction import LINEUP as AUCTION_LINEUP
from tests.unit.test_recommend_live import BASELINES, BY_SCORE, PLAIN, context_for, drafted
from tests.unit.test_report_build import BASELINES as REPORT_BASELINES
from tests.unit.test_report_build import QUICK, snake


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


def found(engine: DraftEngine, everyone: dict[str, Adjusted]) -> dict[str, Adjusted]:
    return found_by_name(engine, engine.snapshot().teams, everyone)


def test_namesakes_nobody_can_tell_apart_are_not_guessed_at() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"), ("sleeper:2", "Sam Back", "MIA"))
    engine = picked(context_for(), unmatched(7, "Sam Back", Position.RB, "BUF"))
    assert found(engine, everyone) == {}
    # Either could be the man drafted, so neither is suggested.
    assert gone_keys(engine, everyone) == {"espn:7", "sleeper:1", "sleeper:2"}


def test_a_namesake_already_drafted_under_his_own_id_is_not_counted_twice() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"), ("sleeper:2", "Sam Back", "MIA"))
    own = PlayerRef(
        platform_id="1",
        player_key="sleeper:1",
        name="Sam Back",
        position=Position.RB,
        nfl_team=None,
    )
    engine = picked(context_for(), own, unmatched(7, "Sam Back", Position.RB))
    assert found(engine, everyone) == {"espn:7": everyone["sleeper:2"]}


def test_two_unmatched_players_never_share_one_projection() -> None:
    everyone = board(("sleeper:1", "Sam Back", "DET"))
    engine = picked(
        context_for(),
        unmatched(7, "Sam Back", Position.RB),
        unmatched(8, "Sam Back", Position.RB),
    )
    assert found(engine, everyone) == {}


def test_my_unmatched_auction_buys_count_at_their_own_projections() -> None:
    context = make_context(
        teams=2,
        rounds=len(AUCTION_LINEUP),
        lineup=AUCTION_LINEUP,
        draft_type=DraftType.AUCTION,
        budget=100,
    )
    back = next(b for b in AUCTION_BASELINES if b.player_id == "sleeper:r1")
    named = [b.model_copy(update={"name": "Sam Ra"}) if b is back else b for b in AUCTION_BASELINES]

    def bought(player: PlayerRef) -> DraftEngine:
        engine = DraftEngine(context)
        pick = make_pick(context, 1, player, manager_id="m1", amount=10)
        engine.apply(PickMade(pick=pick))
        return engine

    matched = make_player("r1", Position.RB)
    blind = advise_auction(
        bought(unmatched(1, "Sam Ra", Position.RB)), "m1", named, adp=AUCTION_ADP
    )
    seeing = advise_auction(bought(matched), "m1", named, adp=AUCTION_ADP)
    assert blind[2] == ()  # nobody is unknown
    assert [o.gain for o in blind[0].options] == [o.gain for o in seeing[0].options]


def test_the_draft_report_counts_an_unmatched_pick_as_the_player_he_is() -> None:
    best = next(b for b in REPORT_BASELINES if b.player_id == "sleeper:q0")
    named = [b.model_copy(update={"name": "Sam Qa"}) if b is best else b for b in REPORT_BASELINES]
    seeing = snake("m1")
    blind = DraftEngine(seeing.context)
    for pick in seeing.picks:
        if pick.player.player_key == "sleeper:q0":
            stranger = unmatched(1, "Sam Qa", Position.QB)
            pick = make_pick(seeing.context, pick.pick_no, stranger)
        blind.apply(PickMade(pick=pick))
    report = report_draft(blind, named, sim=QUICK)
    top = next(team for team in report.teams if team.manager_id == "m1")
    assert top.without_projection == ()
    assert top.lineup[0].player_name == "Sam Qa"
    # Nor is he also a free agent: the waiver wire, and so every number, is the same.
    seen = report_draft(seeing, named, sim=QUICK)
    assert [(t.manager_id, t.points, t.win_rate) for t in report.teams] == [
        (t.manager_id, t.points, t.win_rate) for t in seen.teams
    ]
    assert [t.lineup for t in report.teams] == [t.lineup for t in seen.teams]
