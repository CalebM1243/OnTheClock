"""Advice from a draft the engine follows: the engine, the values and the predictions
joined up.

Two teams, four rounds (snake: m1 picks 1, 4, 5, 8), a lineup of QB, RB, WR and one
bench spot, and four players at each position. After three picks (m1: the best back;
m2: the best passer and receiver) m1 is on the clock with picks 4 and 5.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest

from ontheclock.domain.enums import Platform, Position, RosterSlot
from ontheclock.domain.events import PickMade
from ontheclock.domain.models import DraftContext, Keeper, RosterRequirements
from ontheclock.engine import DraftEngine
from ontheclock.prediction.live import AvailabilityReport, PlayerOdds
from ontheclock.recommend.limits import has_a_use
from ontheclock.recommend.live import (
    LIVE_ADVICE,
    LIVE_TEAM,
    AdviceUnavailableError,
    advise_draft,
)
from ontheclock.recommend.picks import LATER_WEIGHT, TOO_CLOSE, AdviceSettings
from ontheclock.recommend.team import Role, TeamSettings
from ontheclock.valuation.findings import Finding
from ontheclock.valuation.value import Baseline
from tests.factories import make_context, make_pick, make_player

QB, RB, WR = Position.QB, Position.RB, Position.WR
LINEUP = [RosterSlot.QB, RosterSlot.RB, RosterSlot.WR, RosterSlot.BENCH]
POINTS = {
    "q1": 300.0, "q2": 280.0, "q3": 250.0, "q4": 240.0,
    "r1": 200.0, "r2": 180.0, "r3": 150.0, "r4": 100.0,
    "w1": 190.0, "w2": 170.0, "w3": 140.0, "w4": 90.0,
}  # fmt: skip
POSITION = {"q": QB, "r": RB, "w": WR}
BASELINES = [
    Baseline(player_id=f"sleeper:{pid}", name=pid.upper(), position=POSITION[pid[0]], points=pts)
    for pid, pts in POINTS.items()
]
BACKUP = 1 - math.exp(-0.15)  # every position has one slot
PLAIN = TeamSettings(breakout_capture=0.0, count_wire=False)
BY_SCORE = AdviceSettings()  # (the live advice's own weigh later turns and settle ties)
"""For the numbers worked by hand: one absence rate, and no worth for a breakout."""


def context_for(**overrides: Any) -> DraftContext:
    return make_context(teams=2, rounds=4, lineup=LINEUP, **overrides)


def drafted(context: DraftContext, *player_ids: str) -> DraftEngine:
    """An engine on ``context`` with these players picked, in order, from pick 1."""
    engine = DraftEngine(context)
    for pick_no, player_id in enumerate(player_ids, start=1):
        player = make_player(player_id, POSITION.get(player_id[0]))
        engine.apply(PickMade(pick=make_pick(context, pick_no, player)))
    return engine


def report_for(
    engine: DraftEngine,
    manager_id: str,
    odds: Mapping[str, tuple[float, float | None]],
    after: Mapping[str, float] | None = None,
) -> AvailabilityReport:
    turn = engine.picks_until_next_turn(manager_id)
    return AvailabilityReport(
        draft_id=engine.context.draft_id,
        engine_version=engine.version,
        manager_id=manager_id,
        model_name="test",
        adp_key="test",
        runs=100,
        on_the_clock=not turn.picks,
        next_pick_no=turn.next_pick_no,
        following_pick_no=None,
        picks_before_next=len(turn.picks),
        picks_before_following=None,
        players=tuple(
            PlayerOdds(
                player_id=player_id,
                name=player_id.upper(),
                position=POSITION[player_id[0]],
                adp=1.0,
                p_next=p_next,
                p_following=p_following,
                p_after=(after or {}).get(player_id),
            )
            for player_id, (p_next, p_following) in odds.items()
        ),
        opponents=(),
    )


def test_the_board_as_it_stands_sets_the_levels_and_the_options() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    result = advise_draft(engine, "m1", BASELINES, team=PLAIN, settings=BY_SCORE)
    assert (result.draft_id, result.manager_id, result.engine_version) == (
        "d1", "m1", engine.version
    )  # fmt: skip
    assert (result.on_the_clock, result.pick_no, result.following_pick_no) == (True, 4, 5)
    assert result.odds_engine_version is None
    # Open across the league: a QB and a WR slot (m1), an RB slot (m2), two bench
    # spots. One of each position starts, so the second left is the replacement; the
    # bench spots go to a passer and a back (thirds, the odd ones in position order).
    assert result.replacement == {QB: 250.0, RB: 150.0, WR: 140.0}
    assert result.waiver == {QB: 240.0, RB: 100.0, WR: 140.0}
    advice = result.advice
    assert advice.open_slots == (RosterSlot.QB, RosterSlot.WR)
    assert advice.candidates == 9  # twelve players, three taken
    assert (advice.looked_ahead, advice.why_not_ahead) == (
        False,
        "no pick predictions for this draft",
    )
    worth = {option.player_id: option.team_value for option in advice.options}
    assert worth["sleeper:q2"] == 30.0  # over the replacement passer
    assert worth["sleeper:w2"] == 30.0
    assert worth["sleeper:q3"] == 0.0  # the replacement himself
    assert worth["sleeper:r2"] == pytest.approx(BACKUP * (180.0 - 100.0))  # a backup
    assert worth["sleeper:r4"] == 0.0
    assert [option.player_id for option in advice.options[:3]] == [
        "sleeper:q2", "sleeper:w2", "sleeper:r2"
    ]  # fmt: skip
    first = advice.options[0]
    assert (first.name, first.position, first.role, first.slot) == (
        "Q2", QB, Role.STARTER, RosterSlot.QB
    )  # fmt: skip
    # On the league's board: 30 over replacement, no risk or upside known.
    assert first.value == 30.0
    assert result.roster_without_projection == ()


def test_predictions_bring_the_look_ahead_and_the_chances() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    # m1 is on the clock, so everyone is there now whatever the report's first number
    # says; the second number is the chance of lasting to m1's following pick.
    odds = {"q2": (0.3, 1.0), "w2": (0.3, 0.1), "r2": (0.3, 0.5), "q3": (0.3, 1.0)}
    result = advise_draft(
        engine,
        "m1",
        BASELINES,
        report=report_for(engine, "m1", odds),
        team=PLAIN,
        settings=AdviceSettings(ahead=1),
    )
    assert result.odds_engine_version == engine.version
    advice = result.advice
    assert advice.looked_ahead
    by_id = {option.player_id: option for option in advice.options}
    receiver, passer = by_id["sleeper:w2"], by_id["sleeper:q2"]
    assert (receiver.p_here, receiver.stays, passer.stays) == (1.0, 0.1, 1.0)
    assert receiver.p_top is None
    # Receiver now, passer next time (he is sure to be there): 30 + 30.
    assert receiver.score == pytest.approx(60.0)
    # Passer now: the receiver one time in ten; otherwise the best back for the bench
    # if he lasts (half the time), otherwise the next back, whom the report does not
    # list and who is therefore taken to be there.
    spare, next_spare = BACKUP * 80.0, BACKUP * 50.0
    assert passer.next_best == pytest.approx(
        30.0 * 0.1 + spare * 0.5 * 0.9 + next_spare * 0.5 * 0.9
    )
    assert advice.options[0].player_id == "sleeper:w2"
    # A player the predictions do not list is taken to last.
    assert by_id["sleeper:w4"].stays is None


def test_two_picks_back_to_back_are_advised_as_one_turn() -> None:
    """m2 is on the clock at pick 2 and picks again at 3: nobody can be lost in
    between, so every player "lasts" to the following pick. What waiting costs is who
    is gone at pick 6, after the pair, and the first of the two is advised by that."""
    engine = drafted(context_for(), "r1")
    odds = {pid: (1.0, 1.0) for pid in POINTS if pid != "r1"}
    # The receivers go fast; everyone else will still be there.
    after = {pid: 0.2 if pid[0] == "w" else 1.0 for pid in odds} | {"r2": 0.5}
    paired = report_for(engine, "m2", odds, after).model_copy(
        update={
            "following_pick_no": 3,
            "picks_before_following": 0,
            "after_pick_no": 6,
            "picks_before_after": 2,
        }
    )
    assert paired.on_the_clock
    result = advise_draft(engine, "m2", BASELINES, report=paired, team=PLAIN, settings=BY_SCORE)
    by_id = {option.player_id: option for option in result.advice.options}
    assert [by_id[f"sleeper:{pid}"].stays for pid in ("q1", "w1", "r2", "q2")] == [
        1.0, 0.2, 0.5, 1.0
    ]  # fmt: skip
    # Those chances are about the pick after the pair, and the answer says so.
    assert (result.following_pick_no, result.waiting_pick_no) == (3, 6)
    # The receivers would be gone, so the team can expect less of the position later
    # than the passers leave: the receiver adds more over that, and goes first.
    left = [190.0, 170.0, 140.0, 90.0]
    expected = sum(points * 0.2 * 0.8**better for better, points in enumerate(left))
    assert result.replacement[WR] == pytest.approx(expected)
    assert result.replacement[QB] == 250.0  # sure to last: the level on the board
    assert by_id["sleeper:w1"].team_value > by_id["sleeper:q1"].team_value
    assert result.advice.options[0].player_id == "sleeper:w1"
    # With a wait before the following pick, the report's chances for it are used.
    apart = paired.model_copy(update={"picks_before_following": 1})
    result = advise_draft(engine, "m2", BASELINES, report=apart, team=PLAIN, settings=BY_SCORE)
    assert {option.stays for option in result.advice.options} <= {1.0, None}
    assert result.waiting_pick_no == 3
    # And with no pick after the pair there is nothing to wait for.
    last = paired.model_copy(update={"after_pick_no": None, "picks_before_after": None})
    result = advise_draft(engine, "m2", BASELINES, report=last, team=PLAIN, settings=BY_SCORE)
    assert {option.stays for option in result.advice.options} <= {1.0, None}
    assert result.waiting_pick_no == 3
    # Without odds no pick is named.
    assert advise_draft(engine, "m2", BASELINES).waiting_pick_no is None


def test_before_the_turn_the_chances_of_being_there_are_the_reports() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    # m2 picks next at 6, after m1's two picks.
    odds = {"r2": (0.4, 0.2), "r3": (0.9, 0.45)}
    result = advise_draft(engine, "m2", BASELINES, report=report_for(engine, "m2", odds))
    assert (result.on_the_clock, result.pick_no, result.following_pick_no) == (False, 6, 7)
    by_id = {option.player_id: option for option in result.advice.options}
    assert (by_id["sleeper:r2"].p_here, by_id["sleeper:r2"].stays) == (0.4, 0.5)
    assert (by_id["sleeper:r3"].p_here, by_id["sleeper:r3"].stays) == (0.9, 0.5)
    assert by_id["sleeper:q2"].p_here == 1.0  # not in the report
    best = result.advice.options[0]
    assert best.player_id == "sleeper:r2"  # m2's open slot is the RB slot
    assert best.p_top == 0.4
    stale = report_for(engine, "m2", odds).model_copy(update={"engine_version": 1})
    assert advise_draft(engine, "m2", BASELINES, report=stale).odds_engine_version == 1


def test_a_report_for_someone_else_is_refused() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    report = report_for(engine, "m2", {})
    with pytest.raises(ValueError, match="another team or draft"):
        advise_draft(engine, "m1", BASELINES, report=report)
    elsewhere = report_for(engine, "m1", {}).model_copy(update={"draft_id": "d2"})
    with pytest.raises(ValueError, match="another team or draft"):
        advise_draft(engine, "m1", BASELINES, report=elsewhere)


def test_a_teammate_without_a_projection_counts_as_replacement_level_and_is_named() -> None:
    engine = DraftEngine(context_for())
    context = engine.context
    engine.apply(PickMade(pick=make_pick(context, 1, make_player("zz", RB))))
    result = advise_draft(engine, "m2", BASELINES)
    assert result.roster_without_projection == ()
    engine.apply(PickMade(pick=make_pick(context, 2, make_player("q1", QB))))
    engine.apply(PickMade(pick=make_pick(context, 3, make_player("w1", WR))))
    result = advise_draft(engine, "m1", BASELINES, team=PLAIN, settings=BY_SCORE)
    assert result.roster_without_projection == ("Player zz",)
    # Nobody has taken a known back, so the best two start and the third is the level
    # the unknown one is counted at. The best back left would start over him.
    assert result.replacement[RB] == 180.0
    best_back = next(o for o in result.advice.options if o.player_id == "sleeper:r1")
    assert (best_back.role, best_back.replaces) == (Role.STARTER, "Player zz")
    assert best_back.team_value == pytest.approx(20.0 + BACKUP * (180.0 - 150.0))


def test_findings_change_the_numbers_and_strays_are_counted() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    findings = [
        Finding(
            player_id="sleeper:q2",
            criterion="injury_risk",
            games_expected=8.5,
            confidence=1.0,
            as_of=date(2027, 8, 20),
        ),
        Finding(
            player_id="sleeper:nobody", criterion="age_arc", confidence=1.0, as_of=date(2027, 8, 20)
        ),
    ]
    result = advise_draft(engine, "m1", BASELINES, findings)
    assert result.findings_without_a_player == 1
    hurt = next(o for o in result.advice.options if o.player_id == "sleeper:q2")
    assert hurt.points == 140.0  # half a season
    assert result.replacement[QB] == 240.0  # the other two passers are now the best
    assert result.advice.options[0].player_id == "sleeper:w2"


def test_the_teams_own_settings_reach_the_numbers() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    never_out = advise_draft(
        engine, "m1", BASELINES, team=TeamSettings(absence_rate=0.0, breakout_capture=0.0)
    )
    worth = {option.player_id: option.team_value for option in never_out.advice.options}
    assert worth["sleeper:r2"] == 0.0  # a backup nobody will ever need
    short = advise_draft(engine, "m1", BASELINES, settings=AdviceSettings(show=2))
    assert len(short.advice.options) == 2


# ------------------------------------------------------------------------ limits


def with_limit(limit: int, **overrides: Any) -> DraftContext:
    roster = RosterRequirements.from_slot_list(LINEUP, position_limits={RB: limit})
    return context_for(roster=roster, **overrides)


def test_a_position_limit_the_team_has_reached_rules_the_position_out() -> None:
    engine = drafted(with_limit(1), "r1", "q1", "w1")
    result = advise_draft(engine, "m1", BASELINES)
    assert result.advice.ruled_out == {RB: 3}
    assert all(option.position is not RB for option in result.advice.options)
    # The other team has no back yet.
    assert advise_draft(engine, "m2", BASELINES).advice.ruled_out == {}
    roomy = drafted(with_limit(2), "r1", "q1", "w1")
    assert advise_draft(roomy, "m1", BASELINES).advice.ruled_out == {}


def test_a_kept_player_does_not_count_towards_a_limit() -> None:
    context = with_limit(1, keepers=(Keeper(manager_id="m1", player_platform_id="r1"),))
    engine = DraftEngine(context, player_pool=[make_player("r1", RB)])
    result = advise_draft(engine, "m1", BASELINES)
    assert result.advice.ruled_out == {}
    assert result.advice.candidates == 11  # the kept back is not on the board
    assert result.advice.open_slots == (RosterSlot.QB, RosterSlot.WR)


def test_a_limit_the_team_is_already_over_is_not_enforced_here() -> None:
    engine = drafted(with_limit(1), "r1", "q1", "w1", "r2")
    # m1 has drafted two backs under a "limit" of one: the draft room allowed it.
    result = advise_draft(engine, "m1", BASELINES)
    assert result.advice.ruled_out == {}
    assert any(option.position is RB for option in result.advice.options)


def test_a_limit_another_team_has_gone_past_is_dropped_for_everyone() -> None:
    # m1 is at the "limit" of one back, but m2 drafted two (picks 2 and 3): nobody is
    # being held to it, which is also how the pick predictions read this draft.
    engine = drafted(with_limit(1), "r1", "r2", "r3")
    result = advise_draft(engine, "m1", BASELINES)
    assert result.advice.ruled_out == {}
    assert any(option.position is RB for option in result.advice.options)


def test_the_limits_are_the_ones_the_predictions_were_made_with() -> None:
    engine = drafted(with_limit(1), "r1", "q1", "w1")
    odds = {"q2": (1.0, 0.5), "r2": (1.0, 0.5)}
    # The prediction dropped the limit (it lists none): so does the advice.
    dropped = report_for(engine, "m1", odds)
    assert advise_draft(engine, "m1", BASELINES, report=dropped).advice.ruled_out == {}
    # It kept it: the backs are ruled out for the team that has one.
    kept = dropped.model_copy(update={"position_limits": {RB: 1}})
    assert advise_draft(engine, "m1", BASELINES, report=kept).advice.ruled_out == {RB: 3}
    # A limit of the prediction's that a team has gone past since is dropped all the
    # same (the report can be a pick or two old).
    engine.apply(PickMade(pick=make_pick(engine.context, 4, make_player("r2", RB))))
    late = advise_draft(engine, "m1", BASELINES, report=kept)
    assert late.advice.ruled_out == {}


def test_a_player_is_the_same_position_on_a_team_as_on_the_board() -> None:
    # The platform lists m1's first pick as a receiver; the projections (and so every
    # value here) have him as a running back. He fills the RB slot, not the WR slot.
    context = context_for()
    engine = DraftEngine(context)
    engine.apply(PickMade(pick=make_pick(context, 1, make_player("r1", WR))))
    result = advise_draft(engine, "m1", BASELINES)
    assert result.advice.open_slots == (RosterSlot.QB, RosterSlot.WR)
    # A projection without a position leaves it to the platform.
    blank = [
        one.model_copy(update={"position": None}) if one.player_id == "sleeper:r1" else one
        for one in BASELINES
    ]
    assert advise_draft(engine, "m1", blank).advice.open_slots == (
        RosterSlot.QB,
        RosterSlot.RB,
    )


# -------------------------------------------------------------- no advice to give


def test_a_team_with_no_picks_left_gets_no_options() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1", "q2", "w2", "r2", "q3", "r3")
    result = advise_draft(engine, "m1", BASELINES)
    assert (result.pick_no, result.following_pick_no, result.on_the_clock) == (None, None, False)
    assert result.advice.options == ()
    assert result.advice.why_not_ahead == "the roster is full"


def test_the_last_pick_is_valued_on_its_own() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1", "q2", "w2", "r2", "q3")
    result = advise_draft(engine, "m1", BASELINES)
    assert (result.pick_no, result.following_pick_no, result.on_the_clock) == (8, None, True)
    assert result.advice.why_not_ahead == "this is the team's last pick"
    assert result.advice.unfilled_slots == ()


def test_drafts_that_cannot_be_advised_on_say_why() -> None:
    unordered = DraftEngine(context_for(slot_to_manager_id={}))
    with pytest.raises(AdviceUnavailableError, match="draft order"):
        advise_draft(unordered, "m1", BASELINES)
    with pytest.raises(KeyError, match="no manager 'm9'"):
        advise_draft(DraftEngine(context_for()), "m9", BASELINES)


def test_draft_advice_reads_in_camel_case_for_the_clients() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    sent = advise_draft(engine, "m1", BASELINES).model_dump(mode="json")
    assert set(sent) == {
        "draftId", "engineVersion", "managerId", "onTheClock", "pickNo", "followingPickNo",
        "waitingPickNo",
        "oddsEngineVersion", "replacement", "waiver", "rosterWithoutProjection",
        "findingsWithoutAPlayer", "advice", "auction", "waiting",
    }  # fmt: skip
    assert sent["auction"] is None  # a snake draft
    assert sent["replacement"] == {"QB": 250.0, "RB": 150.0, "WR": 140.0}
    assert sent["advice"]["options"][0]["playerId"] == "sleeper:q2"


# ------------------------------------------------- what the clients show per option


def finding(player: str, criterion: str, **effects: Any) -> Finding:
    return Finding(
        player_id=f"sleeper:{player}",
        criterion=criterion,
        confidence=effects.pop("confidence", 1.0),
        summary=effects.pop("summary", f"{criterion} says so"),
        evidence=effects.pop("evidence", ()),
        as_of=date(2027, 8, 20),
        **effects,
    )


def option(result: Any, player: str) -> Any:
    return next(o for o in result.advice.options if o.player_id == f"sleeper:{player}")


def test_each_option_shows_the_findings_that_move_it_most_at_most_three() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    findings = [
        finding("q2", "usage_role", points_pct=0.02, confidence=0.5),
        finding("q2", "injury_risk", games_expected=12.0, summary="  Hamstring, twice.  "),
        finding("q2", "scheme_team", points_pct=-0.10),
        finding("q2", "upside_contingency", upside_pct=0.05),
        finding("q2", "off_field", points_pct=0.0, summary="Nothing of note"),  # moves nothing
        finding("q2", "age_arc", points_pct=0.2, summary="   "),  # says nothing
    ]
    result = advise_draft(engine, "m1", BASELINES, findings)
    shown = option(result, "q2").findings
    # Five weeks out is 29% of a season; -10% of points; then +5% upside; the 1% (half
    # of 2%, at half confidence) is the fourth and is left out.
    assert [one.criterion for one in shown] == ["injury_risk", "scheme_team", "upside_contingency"]
    injury = shown[0]
    assert (injury.summary, injury.confidence, injury.games, injury.points_change) == (
        "Hamstring, twice.", 1.0, 12.0, 0.0
    )  # fmt: skip
    assert shown[1].points_change < 0
    # Players without findings show none.
    assert option(result, "w2").findings == ()


def test_only_plain_web_links_reach_the_clients() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    evidence = (
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "https://example.com/a",
        "https://example.com/a",  # the same twice: once
        "ftp://example.com/b",
        "https:///no-host",
        "https://example.com/has space",
        "https://example.com/\u0007bell",
        "https://example.com/" + "x" * 600,
        "http://[::1",  # not an address at all
        "HTTP://example.com/c",
        "https://example.com/d",
        "https://example.com/e",  # past the third
    )
    result = advise_draft(
        engine, "m1", BASELINES, [finding("q2", "scheme_team", points_pct=0.1, evidence=evidence)]
    )
    (shown,) = option(result, "q2").findings
    assert shown.links == (
        "https://example.com/a",
        "HTTP://example.com/c",
        "https://example.com/d",
    )


def test_each_option_carries_its_nfl_team_from_the_projections() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    baselines = [
        one.model_copy(update={"nfl_team": "KC"}) if one.player_id == "sleeper:q2" else one
        for one in BASELINES
    ]
    result = advise_draft(engine, "m1", baselines)
    assert option(result, "q2").nfl_team == "KC"
    assert option(result, "w2").nfl_team is None
    sent = result.model_dump(mode="json")["advice"]["options"]
    first = next(one for one in sent if one["playerId"] == "sleeper:q2")
    assert (first["nflTeam"], first["findings"]) == ("KC", [])


def test_option_findings_read_in_camel_case_for_the_clients() -> None:
    engine = drafted(context_for(), "r1", "q1", "w1")
    result = advise_draft(
        engine,
        "m1",
        BASELINES,
        [finding("q2", "injury_risk", games_expected=10.0, evidence=("https://example.com",))],
    )
    sent = result.model_dump(mode="json")["advice"]["options"]
    first = next(one for one in sent if one["playerId"] == "sleeper:q2")
    assert first["findings"] == [
        {
            "criterion": "injury_risk",
            "summary": "injury_risk says so",
            "confidence": 1.0,
            "pointsChange": 0.0,
            "games": 10.0,
            "links": ["https://example.com"],
        }
    ]


def test_the_live_advice_counts_breakouts_and_measured_absences() -> None:
    """Without settings of the caller's, the advice knows how easily the wire yields
    a starter at each position and how often each position is out."""
    engine = drafted(context_for(), "r1", "q1", "w1")
    plain = advise_draft(engine, "m1", BASELINES, team=PLAIN, settings=BY_SCORE)
    live = advise_draft(engine, "m1", BASELINES)
    before = {option.player_id: option.team_value for option in plain.advice.options}
    after = {option.player_id: option.team_value for option in live.advice.options}
    # A backup back is worth more for the season he might have, a starter the same.
    assert after["sleeper:r2"] > before["sleeper:r2"]
    assert after["sleeper:q2"] == before["sleeper:q2"]
    # Its own settings: later turns weighed and near ties settled. The measured
    # absence and kept-lead tables are left out: they cost points in the replays.
    assert AdviceSettings(later_weight=LATER_WEIGHT, too_close=TOO_CLOSE) == LIVE_ADVICE
    assert (LATER_WEIGHT, TOO_CLOSE) == (0.95, 1.0)
    assert TeamSettings() == LIVE_TEAM


def test_the_odds_reach_the_advice_on_espn_too() -> None:
    """The odds name players by Sleeper id on every platform. Keyed by the draft's
    platform they matched nobody on ESPN, and every player was taken to last."""
    engine = drafted(context_for(platform=Platform.ESPN), "r1", "q1", "w1")
    odds = {"q2": (0.3, 1.0), "w2": (0.3, 0.1)}
    result = advise_draft(engine, "m1", BASELINES, report=report_for(engine, "m1", odds))
    by_id = {option.player_id: option for option in result.advice.options}
    assert (by_id["sleeper:w2"].stays, by_id["sleeper:q2"].stays) == (0.1, 1.0)
    assert result.advice.looked_ahead


def test_a_player_listed_twice_for_one_team_counts_once() -> None:
    """Found by the fuzz tests: a source that lists one player at two picks of the same
    team (the engine keeps both and notes it) made the advice raise "a player is on
    the team twice" for that team for the rest of the draft."""
    engine = drafted(context_for(), "r1", "q1", "w1", "r1")  # m1 makes picks 1 and 4
    assert any("drafted twice" in note for note in engine.snapshot().anomalies)
    result = advise_draft(engine, "m1", BASELINES, team=PLAIN, settings=BY_SCORE)
    assert result.pick_no == 5
    assert RosterSlot.RB not in result.advice.open_slots  # r1 fills the RB slot, once
    assert "sleeper:r1" not in {option.player_id for option in result.advice.options}


# ---------------------------------------------------- no counting a player undrafted

DEF = Position.DEF
SPENT_LINEUP = [RosterSlot.WR, RosterSlot.DEF, RosterSlot.BENCH, RosterSlot.BENCH]
"""Two teams that each start one receiver and one defense: once both have a receiver,
no team in the league has that slot open."""


def spent_board(
    mine: float = 178.0,
) -> tuple[DraftEngine, list[Baseline]]:
    """m1 on the clock (pick 4, then 5) starting a ``mine``-point receiver; both teams
    have a receiver, and receivers of 198 and 174 points are left with a defense."""
    context = make_context(teams=2, rounds=4, lineup=SPENT_LINEUP)
    engine = DraftEngine(context)
    for pick_no, (pid, position) in enumerate(
        [("mine", WR), ("theirs", WR), ("stash", RB)], start=1
    ):
        engine.apply(PickMade(pick=make_pick(context, pick_no, make_player(pid, position))))
    players = [
        ("mine", WR, mine), ("theirs", WR, 200.0), ("stash", RB, 50.0),
        ("w198", WR, 198.0), ("w174", WR, 174.0),
        ("d1", DEF, 120.0), ("d2", DEF, 100.0), ("d3", DEF, 90.0),
    ]  # fmt: skip
    return engine, [
        Baseline(player_id=f"sleeper:{pid}", name=pid, position=position, points=points)
        for pid, position, points in players
    ]


def spent_report(
    engine: DraftEngine, odds: Mapping[str, tuple[float, float]], **changes: Any
) -> AvailabilityReport:
    turn = engine.picks_until_next_turn("m1")
    positions = {"w": WR, "d": DEF}
    return AvailabilityReport(
        draft_id=engine.context.draft_id,
        engine_version=engine.version,
        manager_id="m1",
        model_name="test",
        adp_key="test",
        runs=100,
        on_the_clock=True,
        next_pick_no=turn.next_pick_no,
        following_pick_no=5,
        picks_before_next=0,
        picks_before_following=2,
        players=tuple(
            PlayerOdds(
                player_id=pid,
                name=pid,
                position=positions[pid[0]],
                adp=1.0,
                p_next=p_next,
                p_following=p_following,
            )
            for pid, (p_next, p_following) in odds.items()
        ),
        opponents=(),
    ).model_copy(update=changes)


UNLIKELY_TO_LAST = {"w198": (1.0, 0.1), "w174": (1.0, 0.9), "d1": (1.0, 1.0), "d2": (1.0, 1.0)}


def test_a_receiver_nobody_else_needs_is_not_counted_before_he_is_drafted() -> None:
    engine, baselines = spent_board()
    without = advise_draft(engine, "m1", baselines, team=PLAIN, settings=BY_SCORE)
    assert without.replacement[WR] == 198.0  # the best left: nobody has the slot open
    report = spent_report(engine, UNLIKELY_TO_LAST)
    result = advise_draft(engine, "m1", baselines, report=report, team=PLAIN, settings=BY_SCORE)
    expected = 198.0 * 0.1 + 174.0 * 0.9 * 0.9
    assert result.replacement[WR] == pytest.approx(expected)
    assert result.waiver[WR] <= result.replacement[WR]
    by_id = {option.player_id: option for option in result.advice.options}
    # His lead over the team's own receiver, not nothing.
    assert by_id["sleeper:w198"].team_value >= 20.0
    assert by_id["sleeper:d1"].stays == 1.0
    assert result.advice.options[0].player_id == "sleeper:w198"


def test_a_receiver_sure_to_last_leaves_the_level() -> None:
    engine, baselines = spent_board()
    report = spent_report(engine, {**UNLIKELY_TO_LAST, "w198": (1.0, 1.0)})
    result = advise_draft(engine, "m1", baselines, report=report, team=PLAIN, settings=BY_SCORE)
    assert result.replacement[WR] == 198.0


def test_a_position_many_teams_still_need_keeps_its_levels() -> None:
    engine, baselines = spent_board()
    report = spent_report(engine, UNLIKELY_TO_LAST | {"d1": (1.0, 0.9), "d2": (1.0, 0.9)})
    plain = advise_draft(engine, "m1", baselines, team=PLAIN, settings=BY_SCORE)
    result = advise_draft(engine, "m1", baselines, report=report, team=PLAIN, settings=BY_SCORE)
    assert plain.replacement[DEF] == 90.0  # both teams still need one
    assert (result.replacement[DEF], result.waiver[DEF]) == (90.0, plain.waiver[DEF])


def test_the_first_of_two_picks_back_to_back_looks_past_the_pair() -> None:
    engine, baselines = spent_board()
    report = spent_report(
        engine,
        {"w198": (1.0, 1.0), "w174": (1.0, 1.0)},
        picks_before_following=0,
        after_pick_no=8,
        picks_before_after=2,
    )
    players = tuple(
        one.model_copy(update={"p_after": 0.1 if one.player_id == "w198" else 0.9})
        for one in report.players
    )
    report = report.model_copy(update={"players": players})
    result = advise_draft(engine, "m1", baselines, report=report, team=PLAIN, settings=BY_SCORE)
    assert result.replacement[WR] == pytest.approx(198.0 * 0.1 + 174.0 * 0.9 * 0.9)


def test_the_last_pick_leaves_the_levels() -> None:
    context = make_context(teams=2, rounds=2, lineup=[RosterSlot.WR, RosterSlot.BENCH])
    engine = DraftEngine(context)
    for pick_no, pid in enumerate(["mine", "theirs", "other"], start=1):
        engine.apply(PickMade(pick=make_pick(context, pick_no, make_player(pid, WR))))
    baselines = [
        Baseline(player_id=f"sleeper:{pid}", name=pid, position=WR, points=points)
        for pid, points in [("mine", 178.0), ("theirs", 200.0), ("w198", 198.0), ("w174", 174.0)]
    ]
    report = spent_report(
        engine, {"w198": (1.0, 0.1)}, following_pick_no=None, picks_before_following=None
    )
    result = advise_draft(engine, "m1", baselines, report=report)
    assert result.following_pick_no is None
    assert result.replacement[WR] == 198.0


@pytest.mark.parametrize("chance", [0.0, 0.3, 1.0])
def test_a_capped_level_stays_between_nothing_and_the_uncapped_one(chance: float) -> None:
    engine, baselines = spent_board()
    plain = advise_draft(engine, "m1", baselines)
    odds = {pid: (1.0, chance) for pid in ("w198", "w174", "d1", "d2", "d3")}
    result = advise_draft(engine, "m1", baselines, report=spent_report(engine, odds))
    for position, level in result.replacement.items():
        assert 0.0 <= level <= plain.replacement[position]
        assert result.waiver[position] <= level


def test_a_kicker_is_an_option_only_where_a_league_starts_one() -> None:
    kickers = [
        Baseline(player_id=f"sleeper:k{n}", name=f"K{n}", position=Position.K, points=150.0 - n)
        for n in range(3)
    ]

    def listed(lineup: list[RosterSlot], players: list[Baseline]) -> list[tuple[str, float]]:
        engine = drafted(make_context(teams=2, rounds=5, lineup=lineup), "r1", "q1", "w1")
        advice = advise_draft(engine, "m1", players, team=PLAIN, settings=BY_SCORE).advice
        return [(option.player_id, option.team_value) for option in advice.options]

    with_spot = [*LINEUP, RosterSlot.K]
    assert "sleeper:k0" in dict(listed(with_spot, BASELINES + kickers))
    # Without the spot, the others keep the order and numbers they have with no kickers at all.
    no_spot = [*LINEUP, RosterSlot.BENCH]
    assert listed(no_spot, BASELINES + kickers) == listed(no_spot, BASELINES)


def test_whom_a_league_has_a_use_for() -> None:
    slots = {RosterSlot.FLEX: 1, RosterSlot.DEF: 1, RosterSlot.K: 0, RosterSlot.BENCH: 5}
    assert not has_a_use(Position.K, slots)
    assert all(has_a_use(position, slots) for position in (QB, RB, Position.DEF, None))
    assert has_a_use(Position.K, {RosterSlot.BENCH: 5})  # starting spots unknown
