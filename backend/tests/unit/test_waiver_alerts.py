"""News alerts on the League page: injured roster players and free players rising fast."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.waivers.alerts import (
    ALERTS_SHOWN,
    AlertAction,
    AlertKind,
    LiveAlert,
    _cleared,
    ranked,
    stake_weeks,
)
from ontheclock.waivers.live import HELPER, LiveAdvice, LivePlayer, Trending, advise

POSITIONS = ("QB", "RB", "WR", "FLEX", "BN", "BN")
AT = datetime(2026, 12, 15, 12, tzinfo=UTC)


def _player(
    pid: str, pos: Position, week_pts: float, per_game: float, injury: str | None = None
) -> LivePlayer:
    return LivePlayer(pid, f"Player {pid}", pos, "KC", injury, week_pts, per_game)


def _advise(
    players: dict[str, LivePlayer], roster: list[str], week: int = 10, **kw: object
) -> LiveAdvice:
    return advise(
        week=week, roster_positions=POSITIONS, roster=roster,
        rostered=frozenset(roster), players=players, budget_left=40, projections_at=AT,
        **kw,  # type: ignore[arg-type]
    )  # fmt: skip


def _team(injury: str | None = None, bench_rb: float = 3.0) -> dict[str, LivePlayer]:
    return {
        "q1": _player("q1", Position.QB, 20.0, 20.0),
        "r1": _player("r1", Position.RB, 0.0 if injury == "Out" else 14.0, 14.0, injury),
        "r2": _player("r2", Position.RB, 10.0, 10.0),
        "w1": _player("w1", Position.WR, 12.0, 12.0),
        "w2": _player("w2", Position.WR, 2.0, 2.0),
        "r3": _player("r3", Position.RB, bench_rb, bench_rb),
    }


ROSTER = ["q1", "r1", "r2", "w1", "w2", "r3"]


def test_a_healthy_roster_has_no_alerts() -> None:
    assert _advise(_team(), ROSTER).alerts == ()


def test_an_out_starter_costs_rest_of_season_points_and_is_benched() -> None:
    advice = _advise(_team("Out"), ROSTER)
    (alert,) = advice.alerts
    assert alert.kind is AlertKind.INJURY
    assert alert.player.player_id == "r1"
    assert alert.action is AlertAction.SIT  # no free agent to replace him with
    assert alert.replacement is None
    # He'd start; ruled out this week, the bench RB (3) fills in for him (14): 11 points
    # this week, and less each week after as his chance of playing recovers.
    assert 11.0 < alert.points_at_stake < 11.0 * 8
    assert "r1" not in advice.starters  # this week's lineup already leaves him out
    assert alert.in_lineup  # ... but healthy he'd start: a starter lost


def test_the_stake_shrinks_with_a_better_backup() -> None:
    weak = _advise(_team("Out", bench_rb=3.0), ROSTER).alerts[0]
    strong = _advise(_team("Out", bench_rb=13.0), ROSTER).alerts[0]
    assert strong.points_at_stake < weak.points_at_stake


def test_a_questionable_player_is_watched_and_costs_less_than_out() -> None:
    q = _advise(_team("Questionable"), ROSTER).alerts[0]
    out = _advise(_team("Out"), ROSTER).alerts[0]
    assert q.action is AlertAction.WATCH
    assert q.in_lineup  # still starts: his projection already weighs the doubt
    assert 0.0 <= q.points_at_stake < out.points_at_stake


def test_an_out_player_with_a_free_replacement_points_to_the_move() -> None:
    players = _team("Out") | {"fa": _player("fa", Position.RB, 13.0, 13.0)}
    advice = _advise(players, ROSTER)
    (alert,) = advice.alerts
    assert alert.action is AlertAction.REPLACE
    assert alert.in_lineup is True
    assert alert.replacement is not None
    assert alert.replacement.add.player_id == "fa"
    assert alert.replacement == advice.moves[0]  # the same move the moves card shows


def test_an_out_bench_player_is_only_benched() -> None:
    players = _team() | {
        "r3": _player("r3", Position.RB, 0.0, 3.0, "Out"),
        "fa": _player("fa", Position.RB, 13.0, 13.0),
    }
    (alert,) = _advise(players, ROSTER).alerts
    assert alert.player.player_id == "r3"
    assert not alert.in_lineup
    assert alert.action is AlertAction.SIT  # no starter lost: the move stands on its own
    assert alert.replacement is None
    assert alert.points_at_stake == 0.0


def test_cleared_undoes_the_doubt_in_the_weekly_projection() -> None:
    players = {
        "q": _player("q", Position.RB, 7.5, 12.0, "Questionable"),
        "o": _player("o", Position.RB, 0.0, 12.0, "Out"),
        "d": _player("d", Position.RB, 2.5, 9.0, "Doubtful"),
    }
    assert _cleared(players, "q", 12.0)["q"].this_week == pytest.approx(10.0)
    assert _cleared(players, "q", 12.0)["q"].injury is None
    assert _cleared(players, "o", 12.0)["o"].this_week == 12.0
    assert _cleared(players, "d", 9.0)["d"].this_week == 9.0  # doubtful: as if ruled out
    assert _cleared(players, "q", 12.0)["o"] is players["o"]


def test_the_stake_ends_at_the_leagues_last_regular_week() -> None:
    # A 14-week regular season at week 12 counts weeks 12-14: three weeks.
    three = _advise(_team("Out"), ROSTER, week=12, last_week=14).alerts[0]
    assert three.weeks == 3
    six = _advise(_team("Out"), ROSTER, week=12, last_week=17).alerts[0]
    assert six.weeks == 6
    assert three.points_at_stake < six.points_at_stake
    assert _advise(_team("Out"), ROSTER, week=12).alerts[0].weeks == 3  # default: 14
    playoffs = _advise(_team("Out"), ROSTER, week=15, last_week=14).alerts[0]
    assert playoffs.weeks == 1
    assert playoffs.points_at_stake == pytest.approx(11.0)  # this playoff week alone
    assert stake_weeks(14, 14) == 1
    assert stake_weeks(1, 14) == 14


def test_late_season_counts_only_the_weeks_left() -> None:
    early = _advise(_team("Out"), ROSTER, week=5, last_week=17).alerts[0]
    late = _advise(_team("Out"), ROSTER, week=17, last_week=17).alerts[0]
    assert late.points_at_stake == pytest.approx(11.0)  # one week left: this week only
    assert early.points_at_stake > late.points_at_stake
    final = _advise(_team("Out"), ROSTER, week=18, last_week=17).alerts[0]
    assert final.points_at_stake == pytest.approx(11.0)  # never zero weeks


def test_rising_free_players_worth_a_claim_are_alerts() -> None:
    players = _team() | {
        "hot": _player("hot", Position.RB, 25.0, 25.0),
        "meh": _player("meh", Position.WR, 1.0, 1.0),
    }
    advice = _advise(players, ROSTER, trending=Trending({"hot": 900, "meh": 5_000}, AT))
    (alert,) = advice.alerts  # "meh" doesn't help this roster
    assert alert.kind is AlertKind.RISING
    assert alert.action is AlertAction.CLAIM
    assert alert.in_lineup is False
    assert alert.adds == 900
    assert alert.weeks == 5  # weeks 10-14, the same scale as an injury's stake
    assert alert.points_at_stake >= HELPER.min_gain
    # Over the same weeks, undiscounted: more than the helper's four discounted weeks.
    assert alert.points_at_stake > advice.trending[0].gain


def test_a_rising_player_and_an_injured_starter_rank_on_one_scale() -> None:
    players = _team("Out") | {"hot": _player("hot", Position.WR, 30.0, 30.0)}
    advice = _advise(players, ROSTER, trending=Trending({"hot": 900}, AT))
    kinds = [a.kind for a in advice.alerts]
    assert sorted(kinds) == [AlertKind.INJURY, AlertKind.RISING]
    stakes = [a.points_at_stake for a in advice.alerts]
    assert stakes == sorted(stakes, reverse=True)
    assert {a.weeks for a in advice.alerts} == {5}


def test_alerts_are_ranked_by_stake_and_capped() -> None:
    base = _player("x", Position.RB, 1.0, 1.0, "Out")
    alerts = [
        LiveAlert(AlertKind.INJURY, replace(base, player_id=f"p{i}"), i % 2 == 0, float(i % 5),
                  AlertAction.SIT)
        for i in range(ALERTS_SHOWN + 4)
    ]  # fmt: skip
    top = ranked(alerts)
    assert len(top) == ALERTS_SHOWN
    # Distinct stakes: the cut drops exactly the smallest, never one of the top eight.
    many = [replace(a, points_at_stake=float(i)) for i, a in enumerate(alerts)]
    kept = ranked(many)
    assert [a.points_at_stake for a in kept] == [float(i) for i in range(ALERTS_SHOWN + 3, 3, -1)]
    assert len(many) > ALERTS_SHOWN + 1
    stakes = [a.points_at_stake for a in top]
    assert stakes == sorted(stakes, reverse=True)
    ties = [a for a in top if a.points_at_stake == 4.0]
    assert [a.in_lineup for a in ties] == sorted((a.in_lineup for a in ties), reverse=True)
    # On a tie, a lineup player ranks before a rising free player.
    injured = LiveAlert(AlertKind.INJURY, replace(base, player_id="z"), True, 5.0, AlertAction.SIT)
    rising = LiveAlert(
        AlertKind.RISING, replace(base, player_id="a"), False, 5.0, AlertAction.CLAIM
    )
    assert [a.player.player_id for a in ranked([rising, injured])] == ["z", "a"]


def test_the_last_regular_week_comes_from_sleepers_playoff_start() -> None:
    from ontheclock.waivers.service import last_regular_week

    assert last_regular_week({"playoff_week_start": 15.0}) == 14
    assert last_regular_week({"playoff_week_start": 18.0}) == 17
    assert last_regular_week({}) is None
    assert last_regular_week({"playoff_week_start": 0.0}) == 18  # no playoffs (#1286)
    for junk in (1.0, 20.0, 14.5, -3.0):
        assert last_regular_week({"playoff_week_start": junk}) is None


def _zero_questionable() -> dict[str, LivePlayer]:
    return _team() | {"r1": _player("r1", Position.RB, 0.0, 18.7, "Questionable")}


def test_a_questionable_player_at_0_has_a_stake_from_his_per_game_number() -> None:
    """Issue #810: ESPN's 0 for a Questionable player isn't a healthy 0."""
    assert _cleared(_zero_questionable(), "r1", 18.7)["r1"].this_week == 18.7
    (alert,) = _advise(_zero_questionable(), ROSTER).alerts
    assert alert.points_at_stake > 0.0


def test_the_alert_says_whether_he_is_in_the_set_lineup() -> None:
    players = _team("Out")
    unknown = _advise(players, ROSTER).alerts[0]
    in_set = _advise(players, ROSTER, set_lineup=frozenset({"q1", "r1", "r2", "w1", "w2"}))
    on_bench = _advise(players, ROSTER, set_lineup=frozenset({"q1", "r2", "w1", "w2", "r3"}))
    assert unknown.in_set_lineup is None
    assert in_set.alerts[0].in_set_lineup is True
    assert on_bench.alerts[0].in_set_lineup is False


def test_no_injury_alert_for_a_player_whose_game_has_started_in_the_last_week() -> None:
    """Only this week counts in the playoffs (week 15 here): nothing to say."""
    out = _advise(_team("Out"), ROSTER, week=15, started=frozenset({"r1"}), last_week=14)
    assert out.alerts == ()
    before = _advise(_team("Out"), ROSTER, week=15, last_week=14)
    assert [a.player.player_id for a in before.alerts] == ["r1"]


def test_with_weeks_left_a_started_player_keeps_a_quiet_alert_without_advice() -> None:
    hurt = _team() | {"r1": _player("r1", Position.RB, 0.0, 14.0, "Out")}
    (alert,) = _advise(hurt, ROSTER, week=10, started=frozenset({"r1"})).alerts
    assert alert.action is AlertAction.PLAYED
    assert alert.started
    assert alert.replacement is None
    # The weeks after this one still cost points while his status stands.
    assert alert.points_at_stake > 0.0


def test_the_roster_is_ordered_by_the_number_shown_once_games_have_started() -> None:
    players = _team()
    advice = _advise(players, ROSTER, started=frozenset({"q1"}))
    shown = [p.this_week for p in advice.roster]
    assert shown == sorted(shown, reverse=True)
    assert advice.started == frozenset({"q1"})


def test_a_player_on_his_bye_has_nothing_to_lose_this_week() -> None:
    """Reviewer M2 of PR 829: no game this week, so healthy is still 0 this week."""
    for tag in ("Questionable", "Out"):
        bye = _team() | {"r1": replace(_player("r1", Position.RB, 0.0, 14.0, tag), bye_week=10)}
        cleared = _cleared(bye, "r1", 14.0, 10)
        assert cleared["r1"].this_week == 0.0
        assert cleared["r1"].injury is None
    # A bye on another week changes nothing.
    other = {"r1": replace(_player("r1", Position.RB, 0.0, 14.0, "Out"), bye_week=11)}
    assert _cleared(other, "r1", 14.0, 10)["r1"].this_week == 14.0


def test_only_a_zero_is_replaced_by_the_per_game_number() -> None:
    kept = {"q": replace(_player("q", Position.RB, 2.0, 18.7, "Questionable"), unmarked=True)}
    assert _cleared(kept, "q", 18.7)["q"].this_week == 2.0


def test_a_started_player_with_a_free_replacement_gets_no_move() -> None:
    players = _team() | {
        "r1": _player("r1", Position.RB, 0.0, 14.0, "Out"),
        "fa": _player("fa", Position.RB, 13.0, 13.0),
    }
    # Control: before his game there is a move to attach to the alert.
    assert _advise(players, ROSTER).alerts[0].replacement is not None
    # He is locked in his seat, so he counts as a starter lost: a move would attach.
    locked = {"r1": RosterSlot.RB}
    started = frozenset({"r1"})
    (alert,) = _advise(players, ROSTER, started=started, locked=locked).alerts
    assert alert.in_lineup
    assert alert.action is AlertAction.PLAYED
    assert alert.replacement is None


def test_with_weeks_left_no_alert_when_the_later_weeks_cost_nothing() -> None:
    players = _team() | {"r3": _player("r3", Position.RB, 0.0, 3.0, "Out")}
    assert _advise(players, ROSTER, started=frozenset({"r3"})).alerts == ()


def test_played_holds_only_players_on_the_roster() -> None:
    from ontheclock.api.waivers import WaiverAdvice

    advice = _advise(_team(), ROSTER, started=frozenset({"q1", "someone-else"}))
    assert advice.started == frozenset({"q1"})
    assert WaiverAdvice.of(advice).played == ["q1"]


def test_the_roster_order_uses_the_number_shown() -> None:
    players = _team() | {
        "r1": _player("r1", Position.RB, 20.0, 14.0, "Out"),  # shown as 0: ruled out
        "r2": replace(_player("r2", Position.RB, 10.0, 10.0, "Questionable"), share=0.5),
    }
    advice = _advise(players, ROSTER, started=frozenset({"q1"}))
    names = [p.player_id for p in advice.roster]
    assert names.index("r2") < names.index("w2")  # counted 5.0 (half of 10) beats 2.0
    assert names.index("r1") > names.index("w2")  # ruled out: 0, not 20


def test_the_counted_number_decides_the_order_not_the_full_one() -> None:
    """A Questionable player at 10 counted half (5) sits below a healthy 7."""
    players = _team(bench_rb=7.0) | {
        "r2": replace(_player("r2", Position.RB, 10.0, 10.0, "Questionable"), share=0.5),
    }
    names = [p.player_id for p in _advise(players, ROSTER, started=frozenset({"q1"})).roster]
    assert names.index("r3") < names.index("r2")


@pytest.mark.parametrize("settled", [False, True])
def test_the_alert_says_when_the_inactives_are_out(settled: bool) -> None:
    """Issue #893: a Questionable player whose number was read after the inactive list
    came out is flagged, so the page doesn't ask to check them."""
    from ontheclock.api.waivers import WaiverAdvice

    players = _team("Questionable")
    players["r1"] = replace(players["r1"], doubt_settled=settled)
    advice = _advise(players, ROSTER)
    out = WaiverAdvice.of(advice)
    (alert,) = out.alerts
    assert alert.action == "watch"
    assert alert.inactives_out is settled


def test_a_sleeper_number_read_after_kickoff_is_not_marked_down_either() -> None:
    """Sleeper leagues have no ESPN number to drop back to: one read once the game is
    under way counts in full, as one read just before it (issue #893)."""
    from datetime import timedelta

    from ontheclock.waivers.live import QUESTIONABLE_SHARE, with_doubt

    kickoff = AT + timedelta(hours=1)
    player = _player("r1", Position.RB, 14.0, 14.0, "Questionable")
    before = with_doubt(player, kickoff, kickoff - timedelta(minutes=1))
    after = with_doubt(player, kickoff, kickoff + timedelta(minutes=30))
    assert (before.share, before.doubt_settled) == (after.share, after.doubt_settled) == (1.0, True)
    early = with_doubt(player, kickoff, kickoff - timedelta(hours=3))
    assert (early.share, early.doubt_settled) == (QUESTIONABLE_SHARE, False)


@pytest.mark.parametrize("number", [0.0, 12.0])
def test_a_number_of_0_after_the_inactives_never_says_he_is_projected(number: float) -> None:
    """Sleeper can show 0 before its tag moves (and ESPN may have no Sleeper match): the
    alert keeps asking to check, whatever platform the number came from."""
    from datetime import timedelta

    from ontheclock.waivers.live import with_doubt

    kickoff = AT + timedelta(hours=1)
    player = _player("r1", Position.RB, number, 14.0, "Questionable")
    settled = with_doubt(player, kickoff, kickoff - timedelta(minutes=30))
    assert settled.doubt_settled is (number > 0)
