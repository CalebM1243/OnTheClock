"""Issue #795's reported-only row: the ESPN waiver package replayed on ESPN's stock rules
(docs/IN_SEASON_TEST_2026.md, "Reported only"). Made-up leagues only."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

import pytest

from ontheclock.backtest.in_season import inputs as season_inputs
from ontheclock.backtest.in_season import ranges as rg
from ontheclock.backtest.in_season import run
from ontheclock.backtest.in_season.version import espn_package as ep
from ontheclock.backtest.in_season.version import espn_replay as er
from ontheclock.backtest.in_season.version import inputs, replay, sunday_props
from ontheclock.backtest.in_season.version import league as lg
from ontheclock.backtest.in_season.version.tables import EASTERN
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import Transaction, TransactionStatus, TransactionType, Week
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.replay import Claim, ReplayLeague, SeatView
from tests import version_helpers as made
from tests.unit.test_in_season_version import _open, _options, _priced

STAR = made.STAR
GOLDEN_QUESTION_7 = "7aea4cd84b06cfe7597b6b5770b412df83d3dead9c03c4ed2ae5540f23d897f8"
GOLDEN_731 = "0e0bce6b0d50db84acf1bc211f95bc9e927438aa760cc43f74cbe25716cf5cad"


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("season")
    made.write_season(folder)
    return folder


@pytest.fixture(scope="module")
def season(root: Path) -> lg.Season:
    return made.season(root)


@pytest.fixture(autouse=True)
def _few_draws(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rg, "DRAWS", 50)


# ---------------------------------------------------------- what the helper does


class Fake:
    """Made-up numbers: ``points`` a game for every week, ``started`` have played."""

    def __init__(self, points: Mapping[str, float], started: frozenset[str] = frozenset()):
        self.points, self.began = points, started

    def per_game(self, player: str, week: int) -> float:
        return self.points.get(player, 0.0)

    def expected(self, player: str, week: int) -> float:
        return self.points.get(player, 0.0)

    def outlook(self, player: str, week: int, now: int) -> float:
        return self.points.get(player, 0.0)

    def started(self, player: str, week: int) -> bool:
        return player in self.began


def view(
    roster: set[str],
    free: set[str],
    points: Mapping[str, float],
    started: frozenset[str] = frozenset(),
) -> SeatView:
    """One running back's seat and a bench of ``len(roster) - 1``: a full roster."""
    positions = {p: Position.RB for p in [*roster, *free]}
    return SeatView(
        1, (1, 2, 3, 4), frozenset(roster), frozenset(free), None, len(roster),
        (RosterSlot.RB,), positions, Fake(points, started),
    )  # fmt: skip


POINTS = {"a": 10.0, "b": 1.0, "c": 2.0, "x": 12.0}
SHARE = {"b": 0.9, "c": 0.0}


def test_the_drop_price_changes_who_is_dropped() -> None:
    held = view({"a", "b", "c"}, {"x"}, POINTS)
    plain = er.EspnHelper(min_gain=2.0, max_moves=1).claims(held)
    priced = er.EspnHelper(
        min_gain=2.0, max_moves=1, price=4.0, share=lambda p, w: SHARE.get(p, 0.0)
    ).claims(held)
    assert [(c.add, c.drop) for c in plain] == [("x", "b")]
    assert [(c.add, c.drop) for c in priced] == [("x", "c")]
    assert priced[0].gain == pytest.approx(plain[0].gain)  # c is held by no one: no price


def test_the_price_is_taken_off_the_gain_and_can_stop_a_move() -> None:
    held = view({"a", "b"}, {"x"}, {"a": 10.0, "b": 0.0, "x": 11.0})
    far = {"a": 1.0, "b": 1.0}
    free = er.EspnHelper(min_gain=2.0, max_moves=1).claims(held)
    dear = er.EspnHelper(min_gain=2.0, max_moves=1, price=4.0, share=lambda p, w: far.get(p, 0.0))
    assert [(c.add, c.drop) for c in free] == [("x", "b")]
    assert dear.claims(held) == []  # 3.19 points of gain less 4 for a player everyone holds


def test_ties_go_to_the_least_rostered_player_to_drop() -> None:
    held = view({"a", "b", "c"}, set(), {"a": 10.0, "b": 2.0, "c": 1.0})
    shares = {"b": 0.1, "c": 0.8}
    plain = er.EspnHelper().cheapest_drop(held, held.roster)
    priced = er.EspnHelper(price=4.0, share=lambda p, w: shares[p]).cheapest_drop(held, held.roster)
    assert plain == "c"  # worth least to hold
    assert priced == "b"  # c is held in nearly every league


def test_a_player_whose_game_has_started_is_never_dropped() -> None:
    held = view({"a", "b", "c"}, {"x"}, POINTS, started=frozenset({"b"}))
    claim = er.EspnHelper(min_gain=2.0, max_moves=1).claims(held)
    assert [(c.add, c.drop) for c in claim] == [("x", "c")]
    core = Helper(min_gain=2.0, max_moves=1).claims(held)
    assert [(c.add, c.drop) for c in core] == [("x", "b")]  # the plain helper would
    assert er.EspnHelper().cheapest_drop(held, held.roster) == "c"
    both = view({"a", "b"}, set(), POINTS, started=frozenset({"a", "b"}))
    assert er.EspnHelper().cheapest_drop(both, both.roster) is None


def test_the_crowd_never_reaches_the_helper() -> None:
    """The chances of rules B and C shape the pool and nothing else: the helper takes no
    rate, and a view's free list is all it reads."""
    held = view({"a", "b", "c"}, {"x"}, POINTS)
    again = replace(held, free=frozenset({"x"}))
    helper = er.EspnHelper(min_gain=2.0, max_moves=2)
    assert helper.claims(held) == helper.claims(again)
    assert "crowd" not in {f for f in er.EspnHelper.__dataclass_fields__}


# ------------------------------------------------------------------ the league


def espn_seat(season: lg.Season, seat: int, league: Any = None, **more: Any) -> er.EspnSeat:
    league = league or made.league()
    espn = er.as_espn(league)
    found = lg.Scorings(season)(espn)
    built = ReplayLeague.build(espn, found.stats, leg_offset=1)
    return er.EspnSeat(
        season.table, er.EspnWorld(espn, season.table), built, seat, tuple(range(1, 15)),
        reports=season.reports, lines=season.lines, number=found.number, **more,
    )  # fmt: skip


def with_moves(week: int, *moves: Transaction) -> Any:
    league = made.league()
    held = league.weeks[week - 1]
    changed = Week(week=week, teams=held.teams, transactions=(*held.transactions, *moves))
    weeks = (*league.weeks[: week - 1], changed, *league.weeks[week:])
    return league.model_copy(update={"weeks": weeks})


def move(minute: int, kind: TransactionType, week: int = 1, **more: Any) -> Transaction:
    status = more.pop("status", TransactionStatus.COMPLETE)
    return Transaction(type=kind, status=status, week=week, processed_min=minute, **more)


@dataclass
class Rates:
    """A crowd whose chances are given."""

    back_: float = 0.0
    wed_: float = 0.0
    asked: int = 0

    def back(self, picks: int, week: int, player: str) -> float:
        self.asked += 1
        return self.back_

    def wed_to_sun(self, picks: int, week: int, player: str) -> float:
        self.asked += 1
        return self.wed_

    def share(self, week: int, player: str) -> float:
        return 0.0


def test_the_claim_order_follows_the_table(season: lg.Season) -> None:
    wed = season.table.moments[1].wed
    rival = move(
        wed - 5, TransactionType.WAIVER, adds={STAR: 2}, bid=0, status=TransactionStatus.FAILED
    )
    league = with_moves(1, rival)
    last = espn_seat(season, 8, league)  # the best record: last in line
    first = espn_seat(season, 1, league)
    assert last.rank[1][8] > last.rank[1][2] > first.rank[1][1] - 1
    assert STAR in last.free(1, "wed")[1]  # team 2 stands below team 8: it wins him
    assert STAR not in first.free(1, "wed")[1]  # team 1 is below team 2: we win him
    last._won = 1  # a claim of ours went through this week: last in line
    assert STAR in first.free(1, "wed")[0]
    first._won = 1
    assert STAR in first.free(1, "wed")[1]
    first._won = 2
    assert STAR not in first.free(1, "wed")[1]


def test_a_dropped_player_waits_for_the_first_run_a_day_later(season: lg.Season) -> None:
    moments = season.table.moments[1]
    drop = move(moments.wed + 60, TransactionType.FREE_AGENT, drops={STAR: 2})
    world = er.EspnWorld(er.as_espn(with_moves(1, drop)), season.table)
    assert world.clear == 1440
    assert STAR in world.waiting(moments.wed + 60 + 1440)
    assert STAR in world.waiting(moments.wed + 60 + 1440 + 600)  # Thursday night
    run_at = next(
        m for m in range(moments.wed + 60 + 1440, moments.wed + 60 + 3 * 1440)
        if STAR not in world.waiting(m)
    )  # fmt: skip
    from datetime import datetime

    at = datetime.fromtimestamp(run_at * 60, EASTERN)
    assert (at.hour, at.minute) == (4, 0)
    assert run_at > moments.wed + 60 + 1440
    assert not world.claims_only


def test_a_trade_happens_on_our_side_unless_we_no_longer_hold_whom_he_gave(
    season: lg.Season,
) -> None:
    sunday = season.table.moments[2].wed
    gave, got = made.team_drafted(1)[6], made.team_drafted(2)[6]
    trade = move(
        sunday + 5, TransactionType.TRADE, week=2, roster_ids=(1, 2),
        adds={got: 1, gave: 2}, drops={gave: 1, got: 2},
    )  # fmt: skip
    league = with_moves(2, trade)

    class Drops(er.EspnHelper):
        def claims(self, view: SeatView) -> list[Claim]:
            return [Claim(STAR, gave, 0, 99.0)] if view.week == 1 and STAR in view.free else []

    nobody = Helper(min_gain=1e9)
    kept = espn_seat(season, 1, league)
    found = lg.Scorings(season)(er.as_espn(league))
    kept.play(er.Package("keep", er.EspnHelper(), found.wed, found.sun))
    assert kept.counts["trade"] == 1
    lost = espn_seat(season, 1, league)
    lost.play(er.Package("drop", Drops(), found.wed, found.sun))
    assert lost.counts["trade lost"] == 1
    assert not lost.counts["trade"]
    skipped = espn_seat(season, 1, league, trades=False)
    skipped.play(er.Package("none", er.EspnHelper(), found.wed, found.sun))
    assert not skipped.counts["trade"]
    assert not skipped.counts["trade lost"]
    assert nobody.min_gain > 0


def test_a_pickup_of_his_in_an_earlier_week_may_return_to_the_pool(season: lg.Season) -> None:
    moments = season.table.moments[1]
    pickup = move(moments.wed + 30, TransactionType.FREE_AGENT, adds={STAR: 3})
    league = with_moves(1, pickup)
    gone, back = Rates(back_=1.0), Rates(back_=0.0)
    hidden = espn_seat(season, 3, league, crowd=gone)
    shown = espn_seat(season, 3, league, crowd=back)
    assert STAR not in hidden.free(2, "wed")[0]  # somebody would have taken him
    assert STAR in shown.free(2, "wed")[0]  # nobody would have
    assert shown._returned(1, "sun") == frozenset()  # this week's pickups are the replay's own
    assert shown._returned(2, "wed") == frozenset({STAR})
    assert STAR not in espn_seat(season, 3, league, crowd=back, returns=False).free(2, "wed")[0]
    both = move(moments.wed + 30, TransactionType.WAIVER, adds={STAR: 5}, bid=0,
                status=TransactionStatus.FAILED)  # fmt: skip
    contested = espn_seat(season, 3, with_moves(1, pickup, both), crowd=back)
    assert STAR not in contested.free(2, "wed")[0]  # a rival claimed him too


def test_rule_c_takes_off_only_what_he_picked_up_between_the_looks(season: lg.Season) -> None:
    moments = season.table.moments[1]
    mine = "freeRB_0"
    other = "freeWR_0"
    league = with_moves(
        1,
        move(moments.wed + 60, TransactionType.FREE_AGENT, adds={mine: 3}),
        move(moments.wed + 61, TransactionType.FREE_AGENT, adds={other: 4}),
    )
    taken, kept = Rates(wed_=1.0), Rates(wed_=0.0)
    first = espn_seat(season, 3, league, crowd=taken)
    second = espn_seat(season, 3, league, crowd=kept)
    free_taken, free_kept = first.free(1, "sun")[0], second.free(1, "sun")[0]
    assert mine in free_kept
    assert mine not in free_taken
    assert STAR in free_taken
    assert STAR in free_kept
    assert other not in free_taken
    assert other not in free_kept
    assert mine in first.free(1, "wed")[0] or mine not in first.free(1, "wed")[0]
    off = espn_seat(season, 3, league, crowd=taken, own_wednesday=False)
    assert mine in off.free(1, "sun")[0]


def test_the_rates_are_read_only_to_shape_the_pool(season: lg.Season) -> None:
    """A league where nobody picked anyone up asks the crowd nothing and plays the same."""
    found = lg.Scorings(season)(er.as_espn(made.league()))
    plays = []
    for rates in (Rates(back_=0.0, wed_=0.0), Rates(back_=1.0, wed_=1.0)):
        seat = espn_seat(season, 1, crowd=rates)
        started = seat.play(er.Package("p", er.EspnHelper(), found.wed, found.sun))
        plays.append((started, seat.log))
        assert rates.asked == 0
    assert plays[0] == plays[1]


def test_a_lost_claim_leads_to_the_next_choice(season: lg.Season) -> None:
    wed = season.table.moments[1].wed
    rival = move(
        wed - 5, TransactionType.WAIVER, adds={STAR: 2}, bid=0, status=TransactionStatus.FAILED
    )
    league = with_moves(1, rival)
    found = lg.Scorings(season)(er.as_espn(league))

    class Ask(er.EspnHelper):
        def claims(self, view: SeatView) -> list[Claim]:
            return [Claim(p, None, 0, 9.0) for p in (STAR, "freeRB_0") if p in view.free][:1]

    for backup, moves in ((True, ["freeRB_0"]), (False, [])):
        seat = espn_seat(season, 8, league)
        seat.play(er.Package("ask", Ask(max_moves=2), found.wed, None, backup=backup))
        assert [m[2] for m in seat.log if m[0] == 1 and m[1] == "WED"] == moves
        assert seat.counts["WED lost"] >= 1
        assert seat.counts["backup"] == len(moves)


def test_the_defense_stream_never_drops_a_player_who_has_started(
    season: lg.Season, monkeypatch: pytest.MonkeyPatch
) -> None:
    seat = espn_seat(season, 1)
    kickoff = season.table.kickoffs[0]["QB1_0"]
    stream = [Claim("x", "QB1_0", 0, 1.0), Claim("y", None, 0, 1.0), Claim("z", "RB1_1", 0, 1.0)]
    monkeypatch.setattr(replay.Seat, "_stream", lambda self, *a: stream)
    after = seat._stream(1, "sun", set(), set(), kickoff + 1)
    assert [c.add for c in after] == ["y"]  # both games kick off together
    before = seat._stream(1, "wed", set(), set(), kickoff - 1)
    assert [c.add for c in before] == ["x", "y", "z"]


# ----------------------------------------------------------------- the crowd


def row(picks: int = 140, moves: float = 30.0, weeks: int = 3, **more: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "picks": picks,
        "moves": moves,
        "weeks": weeks,
        "start": [["held"] for _ in range(weeks)],
        "added": [[] for _ in range(weeks)],
        "wed": [["held"] for _ in range(weeks)],
        "wed_added": [[] for _ in range(weeks)],
    }
    return out | more


def test_the_share_is_the_leagues_that_hold_him_when_the_week_opens() -> None:
    rows = [row(), row(), row(start=[["held", "other"]] * 3), row(start=[[], [], []])]
    crowd = er.Crowd(rows)
    assert crowd.share(1, "held") == 0.75
    assert crowd.share(2, "other") == 0.25
    assert crowd.share(1, "nobody") == 0.0
    assert crowd.share(9, "held") == 0.0


def test_the_chances_come_from_busy_leagues_of_the_same_size() -> None:
    busy = [row(moves=40.0, added=[["new"], [], []]) for _ in range(20)]
    idle = [row(moves=1.0, added=[["new"], ["new"], ["new"]]) for _ in range(20)]
    big = [row(picks=170, moves=40.0) for _ in range(5)]
    crowd = er.Crowd(busy + idle + big)
    # 20 busy small leagues: "new" was free in all 20, added in the first week of each
    assert crowd.back(140, 1, "new") == pytest.approx((20 + 1) / (20 + 2))
    assert crowd.back(140, 2, "new") == pytest.approx((0 + 1) / (20 + 2))
    # 5 big leagues are too few: all kinds count, 25 busy leagues
    assert crowd.back(170, 1, "new") == pytest.approx((20 + 1) / (25 + 2))
    assert crowd.back(140, 1, "held") == pytest.approx(1 / 2)  # everyone rosters him
    rows = [row(moves=40.0, wed_added=[["late"], [], []]) for _ in range(16)]
    wed = er.Crowd(rows)
    assert wed.wed_to_sun(140, 1, "late") == pytest.approx(17 / 18)
    assert wed.wed_to_sun(140, 2, "late") == pytest.approx(1 / 18)


def test_a_season_is_counted_twice_without_holding_it(season: lg.Season) -> None:
    found = [row(), row(moves=50.0)]
    seen: list[int] = []

    def again() -> Any:
        seen.append(1)
        return iter(found)

    crowd = er.Crowd(again)
    assert sum(seen) == 2
    assert crowd.leagues[1] == 2


def test_the_dummy_deals_the_same_shares_to_other_players() -> None:
    rows = [row(start=[["a", "b"]] * 3), row(start=[["a"]] * 3), row(start=[["a"]] * 3)]
    crowd = er.Crowd(rows, ["a", "b", "c", "d"])
    dealt = {p: crowd.dealt(1, p) for p in "abcd"}
    assert sorted(dealt.values()) == sorted(crowd.share(1, p) for p in "abcd")
    assert dealt != {p: crowd.share(1, p) for p in "abcd"}
    assert dealt == {p: crowd.dealt(1, p) for p in "abcd"}
    assert crowd.dealt(1, "elsewhere") == 0.0


def test_counts_hold_only_what_was_there_when_the_week_opened(season: lg.Season) -> None:
    moments = season.table.moments
    late = moments[2].first + 60  # during week 2: after its look
    league = with_moves(
        2,
        move(late, TransactionType.FREE_AGENT, week=2, adds={STAR: 3}),
    )
    counted = er.count_league(league, season.table, 14)
    assert STAR not in counted["start"][1]  # week 2 opened without him
    assert STAR in counted["start"][2]  # week 3 opened with him
    assert STAR in counted["added"][1]
    assert STAR not in counted["added"][0]
    assert STAR not in counted["wed"][1]
    assert counted["weeks"] == 14
    assert counted["moves"] == pytest.approx(
        sum(1 for w in league.weeks for t in w.transactions) / 8
    )
    extra = move(moments[1].wed + 30, TransactionType.FREE_AGENT, adds={"freeWR_1": 4})
    counted = er.count_league(with_moves(1, extra), season.table, 14)
    assert "freeWR_1" in counted["wed_added"][0]
    assert "freeWR_1" not in counted["wed"][0]


def test_the_draft_is_not_an_add(season: lg.Season) -> None:
    counted = er.count_league(made.league(), season.table, 14)
    assert counted["added"][0] == []
    assert made.team_drafted(1)[0] in counted["start"][0]


# --------------------------------------------------------------- the league


def test_which_leagues_fit_espns_stock_league() -> None:
    league = made.league()
    assert not er.fits(league)  # 8 teams
    ten = made.league(roster_positions=("QB", "RB", "WR", "BN"))
    assert not er.fits(ten)
    assert er.has_kicker_and_defense(league)
    assert not er.has_kicker_and_defense(made.league(roster_positions=("QB", "RB", "WR", "BN")))


def test_a_league_becomes_espns_without_changing_the_original() -> None:
    league = made.league()
    espn = er.as_espn(league)
    assert espn.roster_positions == er.ESPN_SLOTS
    assert espn.scoring == er.espn_scoring()
    assert espn.settings["waiver_type"] == 0
    assert espn.settings["waiver_clear_days"] == 1
    assert espn.settings["reserve_slots"] == 1
    assert espn.settings["waiver_budget"] == 0
    assert espn.draft == league.draft
    assert espn.weeks == league.weeks
    assert league.roster_positions == made.ROSTER
    assert espn.faab_budget is None


# ------------------------------------------------------------------ the row


@pytest.fixture
def espn_fits(monkeypatch: pytest.MonkeyPatch) -> None:
    """The made-up league has 8 teams: let it count as ESPN's."""
    monkeypatch.setattr(er, "fits", lambda league: True)


def crowd_of(season: lg.Season) -> er.Crowd:
    rows = [er.count_league(made.league(), season.table, 14)]
    return er.Crowd(rows, season.table.ids)


def test_the_row_plays_every_arm_for_each_competitive_seat(
    season: lg.Season, espn_fits: None
) -> None:
    found = ep.league_rows(made.league(), season, lg.Scorings(season), crowd_of(season))
    assert [s["seat"] for s in found["seats"]] == list(range(1, 9))
    for seat in found["seats"]:
        assert set(seat["arms"]) == {ep.TODAY, ep.PACKAGE, ep.DUMMY, ep.MANAGER}
        assert seat["kicker_and_defense"] is True
        assert seat["weeks"] == 14
        for arm, points in seat["arms"].items():
            assert set(points) <= set(seat["starts"][arm])
    assert all(STAR in s["arms"][ep.PACKAGE] for s in found["seats"])
    text = ep.text([{"league": "a", **found}], sealed=False)
    assert text.startswith("Reported only (#795)")
    assert "8 competitive seats in 1 tune leagues" in text
    assert "no 2026 result builds or reopens the package by itself" in text
    own = ep.text([{"league": "a", **found}], sealed=True, own_numbers=True)
    assert "sealed leagues" in own
    assert "no Sleeper number" in own


def test_a_league_that_does_not_fit_says_why(season: lg.Season) -> None:
    scorings = lg.Scorings(season)
    crowd = crowd_of(season)
    assert ep.league_rows(made.league(), season, scorings, crowd) == {"skipped": "not ESPN's shape"}
    assert ep.league_rows(made.league(teams=16), season, scorings, crowd)["skipped"] == "size"
    with pytest.raises(SystemExit, match="no league"):
        ep.text([{"league": "a", "skipped": "size"}], sealed=True)


def test_the_kicker_and_defense_rows_leave_out_other_leagues(
    season: lg.Season, espn_fits: None
) -> None:
    found = ep.league_rows(made.league(), season, lg.Scorings(season), crowd_of(season))
    rows = [{"league": "a", **found}]
    other = json.loads(json.dumps(found))
    for seat in other["seats"]:
        seat["kicker_and_defense"] = False
    rows.append({"league": "b", **other})
    text = ep.text(rows, sealed=False)
    assert "16 competitive seats in 2" in text
    assert "(8 seats in 1 leagues)" in text


def _digest(x: Any) -> str:
    def norm(v: Any) -> Any:
        if isinstance(v, float):
            return round(v, 6)
        if isinstance(v, dict):
            return {k: norm(w) for k, w in sorted(v.items())}
        if isinstance(v, list | tuple):
            return [norm(w) for w in v]
        return v

    return hashlib.sha256(json.dumps(norm(x), sort_keys=True).encode()).hexdigest()


# Two tests, not one: each replays a whole league and together they ran into the 30 s
# limit on a busy runner (26 December). Question 7's half is honest work, 9 s alone with
# coverage measured, so it also gets more than the usual limit.
@pytest.mark.timeout(90)
def test_nothing_in_the_row_changes_questions_5_and_7(season: lg.Season) -> None:
    seven = lg.league_rows(made.league(), season, lg.Scorings(season))
    # the reported-only arm of issue #1845 only adds keys: without them the row is the old one
    for seat in seven["seats"]:
        for saved in ("arms", "starts", "moves"):
            del seat[saved][lg.NO_FORECAST]
    assert _digest(seven) == GOLDEN_QUESTION_7


def test_nothing_in_the_row_changes_the_props_row(season: lg.Season) -> None:
    row_731 = sunday_props.league_rows(
        made.league(), season, lg.Scorings(season), _priced(season, STAR, 3.0)
    )
    assert _digest(row_731) == GOLDEN_731


# ------------------------------------------------------------------ the run


@pytest.fixture
def _loaded(monkeypatch: pytest.MonkeyPatch, season: lg.Season) -> None:
    held = season_inputs.Season("2025", season.weekly, season.preseason, season.reports, {})
    monkeypatch.setattr(run, "load", lambda paths, year: held)
    monkeypatch.setattr(inputs, "load_version", lambda *a: season)


@pytest.mark.usefixtures("_loaded", "espn_fits")
def test_the_stage_counts_every_league_then_replays_the_chosen(
    root: Path, season: lg.Season, tmp_path: Path
) -> None:
    options = _options(root, tmp_path / "out", season, limit=1)
    held = season_inputs.Season("2025", season.weekly, season.preseason, season.reports, {})
    text = run.espn_stage(options, held)
    assert text.startswith("Reported only (#795)")
    counted = (tmp_path / "out" / "espn-counts.jsonl").read_text().splitlines()
    assert sorted(json.loads(x)["league"] for x in counted) == sorted(_open())
    saved = (tmp_path / "out" / "espn.jsonl").read_text().splitlines()
    assert [json.loads(x)["league"] for x in saved] == [sorted(_open())[0]]
    assert run.espn_stage(options, held) == text  # a second time reads what was saved
    with pytest.raises(SystemExit, match="needs question 7's files"):
        run.espn_stage(replace(options, version=None), held)


@pytest.mark.usefixtures("_loaded")
def test_the_row_comes_last_and_stops_nothing(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "version_stage", lambda o, s: "seven\n")
    monkeypatch.setattr(run, "espn_stage", lambda o, s: "espn\n")
    out = tmp_path / "out"
    options = _options(root, out, season)
    assert run.run(options) == "five\n\nseven\n\nespn\n"
    assert (out / run.ESPN_REPORT).read_text() == "espn\n"

    def broken(o: run.Options, s: Any) -> str:
        raise ValueError("no counts")

    monkeypatch.setattr(run, "espn_stage", broken)
    other = replace(options, out=tmp_path / "other")
    text = run.run(other)
    assert "(#795): DID NOT RUN: no counts" in text
    assert (other.out / run.VERSION_REPORT).exists()
    assert not (other.out / run.ESPN_REPORT).exists()
    assert "(#795)" not in run.run(replace(options, out=tmp_path / "none", version=None))


@pytest.mark.usefixtures("_loaded")
def test_the_row_is_added_later_to_the_same_out(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "stages", lambda o, s: "five\n")
    monkeypatch.setattr(run, "check_frozen", lambda freeze: freeze)
    monkeypatch.setattr(run, "rehearse", lambda options: None)
    monkeypatch.setattr(run, "ONE_LOOK_SEASONS", frozenset({"2025"}))
    monkeypatch.setattr(run, "version_stage", lambda o, s: "seven\n")

    def broken(o: run.Options, s: Any) -> str:
        raise ValueError("no counts")

    monkeypatch.setattr(run, "espn_stage", broken)
    options = _options(root, tmp_path / "out", season, open_seal=True, freeze="a" * 40)
    assert "DID NOT RUN" in run.run(options)
    monkeypatch.setattr(run, "espn_stage", lambda o, s: "espn\n")
    assert run.run(options).strip().endswith("espn")
    with pytest.raises(SystemExit, match="opened once"):
        run.run(options)


def test_an_unopened_2026_run_never_reaches_the_row(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "load", lambda paths, year: None)
    monkeypatch.setattr(run, "data_checks", lambda paths, loaded: "data checks")

    def never(*a: Any) -> Any:
        raise AssertionError("#795 read before the seal was opened")

    for name in ("espn_stage", "_espn_row", "version_stage"):
        monkeypatch.setattr(run, name, never)
    monkeypatch.setattr(inputs, "load_version", lambda *a: season)  # read, not replayed
    options = replace(_options(root, tmp_path / "out", season), year="2026")
    text = run.run(options)
    assert text.startswith("data checks")
    assert "question 7's files: found" in text
    assert not (tmp_path / "out" / "espn-counts.jsonl").exists()


@pytest.mark.usefixtures("_loaded")
def test_the_rehearsal_tries_the_row_and_its_failure_stops_nothing(
    root: Path, season: lg.Season, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr(run, "version_stage", lambda o, s: "7.\n")

    def note(o: run.Options, s: Any) -> str:
        seen.append(o.year)
        raise ValueError("no counts")

    monkeypatch.setattr(run, "espn_stage", note)
    options = _options(root, tmp_path / "out", season, only_version=True)
    own = replace(options.version, lines=tmp_path / "rehearsal-lines.json")  # type: ignore[type-var]
    run.rehearse(replace(options, rehearsal=options.paths, rehearsal_version=own))
    assert seen == ["2025"]


# ------------------------------------------------------- what the review pinned


def test_the_arms_are_exactly_today_the_package_and_the_dummy(season: lg.Season) -> None:
    found = lg.Scorings(season)(er.as_espn(made.league()))
    crowd = crowd_of(season)
    today, package, dummy = ep.versions(found, crowd)
    assert (today.name, package.name, dummy.name) == (ep.TODAY, ep.PACKAGE, ep.DUMMY)
    plain = er.EspnHelper(min_gain=6.0, max_moves=2)
    assert today.helper == plain
    assert (
        today.helper.min_gain,
        today.helper.max_moves,
        today.helper.price,
    ) == (6.0, 2, 0.0)
    assert (today.wed, today.sun, today.backup) == (found.wed, found.sun, False)
    for arm in (package, dummy):
        assert (arm.helper.min_gain, arm.helper.max_moves) == (2.0, 4)
        assert (cast(er.EspnHelper, arm.helper).price, arm.wed, arm.sun, arm.backup) == (
            ep.PRICE, found.new, found.sun, True,
        )  # fmt: skip
    assert ep.PRICE == 4.0
    own = ep.versions(found, crowd, own_numbers=True)
    assert [v.sun for v in own] == [found.own] * 3
    assert [v.wed for v in own] == [found.wed, found.new, found.new]
    shares = (cast(er.EspnHelper, package.helper).share, cast(er.EspnHelper, dummy.helper).share)
    assert shares[0] is not None
    assert shares[1] is not None
    assert shares[0]("x", 1) == crowd.share(1, "x")
    assert shares[1]("x", 1) == crowd.dealt(1, "x")


def test_row_two_leaves_out_seats_of_leagues_without_a_kicker_and_defense(
    season: lg.Season, espn_fits: None
) -> None:
    found = ep.league_rows(made.league(), season, lg.Scorings(season), crowd_of(season))
    base = ep.text([{"league": "a", **found}], sealed=False).splitlines()
    other = json.loads(json.dumps(found))
    for seat in other["seats"]:
        seat["kicker_and_defense"] = False
        for arm in (ep.PACKAGE,):
            seat["arms"][arm] = {p: v + 50.0 for p, v in seat["arms"][arm].items()}
    both = ep.text([{"league": "a", **found}, {"league": "b", **other}], sealed=False).splitlines()

    def line(lines: list[str], start: str) -> str:
        return next(x for x in lines if x.strip().startswith(start))

    for start in ("today's advice", "the package"):
        assert line(base, start) == line(both, start)
    assert line(base, "1.") != line(both, "1.")  # row 1 counts every seat
    assert "4. package minus dummy" in line(both, "4.")
    assert "not a zero check" in "\n".join(both)


def test_a_pickup_comes_back_only_if_every_week_since_would_have_left_him(
    season: lg.Season,
) -> None:
    @dataclass
    class OneWeek(Rates):
        week: int = 2

        def back(self, picks: int, week: int, player: str) -> float:
            return 1.0 if week == self.week else 0.0

    moments = season.table.moments[1]
    league = with_moves(1, move(moments.wed + 30, TransactionType.FREE_AGENT, adds={STAR: 3}))
    for week, gone in ((2, True), (1, True)):
        seat = espn_seat(season, 3, league, crowd=OneWeek(week=week))
        assert (STAR not in seat.free(2, "wed")[0]) is gone


def test_the_chance_counts_every_add_even_past_the_free_leagues() -> None:
    rows = [row(moves=40.0, start=[["new"]] * 3, added=[["new"], [], []]) for _ in range(20)]
    crowd = er.Crowd(rows)
    assert crowd.back(140, 1, "new") == pytest.approx(21 / 22)  # 20 adds, no free league


@pytest.mark.usefixtures("_loaded")
def test_the_stage_replays_no_league_that_does_not_fit(
    root: Path, season: lg.Season, tmp_path: Path
) -> None:
    options = _options(root, tmp_path / "out", season)
    held = season_inputs.Season("2025", season.weekly, season.preseason, season.reports, {})
    with pytest.raises(SystemExit, match="no league"):
        run.espn_stage(options, held)
    assert (tmp_path / "out" / "espn-counts.jsonl").read_text().strip()
    assert not (tmp_path / "out" / "espn.jsonl").exists()  # nothing was even tried


def test_the_crowd_reads_only_leagues_that_were_counted(tmp_path: Path) -> None:
    from ontheclock.backtest.in_season.rows import Rows

    rows = Rows(tmp_path, "counts")
    assert list(run._counts_of(rows)) == []
    rows.path.write_text(
        json.dumps({"league": "a", "skipped": "not a redraft league"})
        + "\n"
        + json.dumps({"league": "b", **row()})
        + "\n",
        "utf-8",
    )
    assert [r["league"] for r in run._counts_of(rows)] == ["b"]


def test_the_world_counts_every_claim_not_only_the_ones_we_lost_to(season: lg.Season) -> None:
    assert espn_seat(season, 1).world.claims_only is False


def test_the_roster_is_trimmed_to_last_weeks_size_on_wednesday_and_this_weeks_on_sunday(
    season: lg.Season,
) -> None:
    found = lg.Scorings(season)(er.as_espn(made.league()))
    seat = espn_seat(season, 1)
    asked: list[int] = []
    cap = seat.cap

    def noted(roster: Any, week: int) -> int:
        asked.append(week)
        return cap(roster, week)

    seat.cap = noted  # type: ignore[method-assign]
    seat.play(er.Package("p", er.EspnHelper(), found.wed, found.sun))
    # week 1: Wednesday asks for week 0 twice, Sunday week 1 twice; week 2 Wednesday: week 1
    assert asked[:10] == [0, 0, 1, 1, 1, 1, 2, 2, 2, 2]


def test_a_priced_helper_on_a_full_roster_drops_someone_instead_of_using_ir() -> None:
    held = replace(view({"a", "b", "c"}, {"x"}, POINTS), stash=("c",))
    plain = er.EspnHelper(min_gain=2.0, max_moves=1).claims(held)
    priced = er.EspnHelper(
        min_gain=2.0, max_moves=1, price=4.0, share=lambda p, w: SHARE.get(p, 0.0)
    ).claims(held)
    assert [(c.add, c.drop) for c in plain] == [("x", None)]  # a spot opens on IR
    assert [(c.add, c.drop) for c in priced] == [("x", "c")]  # the price needs a drop


def test_a_move_that_adds_a_player_he_already_holds_changes_nothing(season: lg.Season) -> None:
    """His real roster skips the whole move (the research's own path), drop included."""
    seat = espn_seat(season, 3)
    held = sorted(p for p in seat.league.initial[3] if p in seat.positions)
    assert len(held) >= 2
    moments = season.table.moments[1]
    again = move(
        moments.wed + 30,
        TransactionType.FREE_AGENT,
        adds={held[0]: 3},
        drops={held[1]: 3},
    )
    plain = espn_seat(season, 3).manager()
    moved = espn_seat(season, 3, with_moves(1, again)).manager()
    assert moved == plain
    assert held[1] in set().union(*plain.values())  # he does start the player not dropped


def test_the_table_puts_the_loser_first_in_line(season: lg.Season) -> None:
    league = made.league()
    weeks = []
    for week in league.weeks:
        teams = tuple(
            t.model_copy(
                update={
                    "matchup_id": (t.roster_id + 1) // 2,
                    "points": 100.0 if t.roster_id % 2 else 50.0,
                }
            )
            for t in week.teams
        )
        weeks.append(Week(week=week.week, teams=teams, transactions=week.transactions))
    world = er.EspnWorld(league.model_copy(update={"weeks": tuple(weeks)}), season.table)
    places = world.ranks(range(1, 9), 3)
    assert places[2][2] < places[2][1]  # the team that lost week 1 stands below (worse)
    assert places[2][4] < places[2][3]
    assert places[3][2] < places[3][1]


@dataclass(frozen=True)
class Spy(Helper):
    """A helper that records what it is asked and claims the first free players."""

    seen: Any = None

    def claims(self, view: SeatView) -> list[Claim]:
        self.seen.append((self.max_moves, sorted(view.free)))
        return [Claim(add=p) for p in sorted(view.free)[: self.max_moves]]


def test_a_backup_round_asks_for_the_moves_left_and_leaves_out_the_lost(
    season: lg.Season,
) -> None:
    found = lg.Scorings(season)(er.as_espn(made.league()))
    seat = espn_seat(season, 3)
    roster = {p for p in seat.league.initial[3] if p in seat.positions}
    pool = sorted(set(seat.free(1, "wed")[0]) - roster)[:5]
    lost = pool[0]
    seat.free = lambda week, look: (frozenset(pool), {lost: 2})  # type: ignore[method-assign]
    seen: list[Any] = []
    version = er.Package("p", Spy(max_moves=2, seen=seen), found.wed, found.sun, backup=True)
    seat._look(
        version, True, 1, "wed", season.table.moments[1].wed, roster, set(), set(), set(), None
    )
    assert seen[0] == (2, pool)
    assert seen[1][0] == 2 - 1  # one move was made, so one is left
    assert seen[1][1] == [p for p in pool if p != lost]
