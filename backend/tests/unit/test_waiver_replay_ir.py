"""IR slots in the waiver backtest (issue 689): the live page's rules on the official
statuses of each week."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.inseason.seasons import LeagueSeason
from ontheclock.waivers import replay as rep
from ontheclock.waivers import stream_replay
from ontheclock.waivers.helper import Helper
from ontheclock.waivers.ir_slots import activate, may_reserve, official_status, reserve_spots
from ontheclock.waivers.knowledge import Knowledge, News
from ontheclock.waivers.replay import Claim, ReplayLeague, SeatSeason, SeatView, replay
from ontheclock.waivers.stats import SeasonStats
from tests.unit.test_waiver_reports import full_rosters, game, injury, make_reports, row
from tests.waiver_helpers import DRAFT, WEEKS, make_season, make_stats

HURT = "w2"  # on seat 1's full roster of six


def _settings(slots: int = 1, **allow: int) -> dict[str, float]:
    out = {"waiver_type": 2.0, "waiver_budget": 100.0, "playoff_week_start": 5.0}
    out["reserve_slots"] = float(slots)
    out |= {f"reserve_allow_{k}": float(v) for k, v in allow.items()}
    return out


def _season(stats: SeasonStats, slots: int = 1, **allow: int) -> LeagueSeason:
    return make_season(stats, settings=_settings(slots, **allow))


@dataclass
class Adder:
    """Adds ``wanted`` in turn, making room with whoever may go to IR."""

    wanted: tuple[str, ...] = ("spare",)
    name: str = "adder"
    seen: list[SeatView] = field(default_factory=list)

    def claims(self, view: SeatView) -> Sequence[Claim]:
        self.seen.append(view)
        add = next((p for p in self.wanted if p in view.free and p not in view.roster), None)
        if add is None or not view.stash:
            return ()
        return (Claim(add, None, to_ir=view.stash[0]),)


def _reserve(*weeks: int, players: Sequence[str] = (HURT,)) -> list[dict[str, str]]:
    return full_rosters({(p, w): "RES" for p in players for w in weeks})


def _play(
    rosters: list[dict[str, str]],
    *,
    out: Sequence[int],
    slots: int = 1,
    injuries: Sequence[dict[str, str]] = (),
    news: News = News.REPORTS,
    strategy: Any = None,
    second_look: bool = False,
    players: Sequence[str] = (HURT,),
    allow_out: int = 0,
) -> tuple[SeatSeason, Any]:
    """Seat 1's season with ``players`` not playing in the weeks ``out``."""
    stats = make_stats(missing={w: set(players) for w in out})
    reports = make_reports(injuries, rosters)
    known = Knowledge(stats, news, reports=reports)
    strategy = strategy or Adder()
    league = ReplayLeague.build(_season(stats, slots, out=allow_out), stats)
    return replay(league, 1, strategy, known, second_look=second_look), strategy


def test_reserve_spots_come_from_the_settings_or_the_positions() -> None:
    stats = make_stats()
    assert reserve_spots(_season(stats, 2)) == 2
    assert reserve_spots(make_season(stats)) == 0
    listed = ("QB", "RB", "WR", "FLEX", "BN", "BN", "IR")
    assert reserve_spots(make_season(stats, roster_positions=listed)) == 1


def test_official_status_reads_the_roster_and_the_report() -> None:
    rosters = full_rosters({("r1", 2): "RES", ("r2", 2): "DEV"})
    reports = make_reports([injury("w1", 2, "Out"), injury("r2", 2, "Out")], rosters)
    assert official_status(reports, "r1", 2) == "ir"
    assert official_status(reports, "w1", 2) == "out"
    assert official_status(reports, "w2", 2) == ""
    assert official_status(reports, "r2", 2) == ""  # practice squad
    assert official_status(reports, "nobody", 2) == ""


def test_a_bye_keeps_the_status_of_the_week_before() -> None:
    games = [game(1), game(2, "CCC", "DDD"), game(3)]
    rosters = [row("w1", w) for w in (1, 3)]
    reports = make_reports([injury("w1", 1, "Out")], rosters, games)
    assert official_status(reports, "w1", 2) == "out"
    assert official_status(reports, "w1", 3) == ""


@pytest.mark.parametrize("status", ["Out", "Doubtful"])
def test_out_and_doubtful_need_the_league_setting(status: str) -> None:
    reports = make_reports([injury("w1", 2, status)])
    key = f"reserve_allow_{status.lower()}"
    assert may_reserve(reports, "w1", 2, {key: 1.0})
    assert not may_reserve(reports, "w1", 2, {key: 0.0})
    assert not may_reserve(reports, "w1", 2, {})


def test_reserve_is_always_allowed_and_questionable_never() -> None:
    reports = make_reports([injury("w1", 2, "Questionable")], _reserve(2))
    everything = {"reserve_allow_out": 1.0, "reserve_allow_doubtful": 1.0}
    assert may_reserve(reports, HURT, 2, {})
    assert not may_reserve(reports, "w1", 2, everything)
    assert not may_reserve(reports, HURT, 0, {})  # nothing is known before week 1


def test_an_add_moves_the_hurt_player_to_ir_instead_of_a_drop() -> None:
    played, adder = _play(_reserve(1, 2, 3, 4), out=(1, 2, 3, 4))
    first, second, third = adder.seen[:3]
    assert first.stash == ()  # week 1's claims know no status yet
    assert second.stash == (HURT,)
    assert played.adds == 1
    assert "spare" in third.roster
    assert HURT not in third.roster
    assert len(third.roster) == third.roster_cap == 6
    assert HURT not in third.free  # still the team's


def test_he_takes_a_roster_spot_again_when_he_is_back() -> None:
    played, adder = _play(_reserve(1, 2), out=(1, 2))
    third, fourth = adder.seen[2:4]
    assert HURT not in third.roster  # Wednesday of week 3 still reads week 2
    assert HURT in fourth.roster  # week 3's roster lists him active again
    assert len(fourth.roster) == 6  # someone was cut for him
    assert played.adds == 1


def test_a_returning_player_plays_the_week_he_is_back() -> None:
    silent = Adder(wanted=("spare",))
    stats = make_stats(missing={1: {"q1"}, 2: {"q1"}})
    reports = make_reports(rosters=_reserve(1, 2, players=("q1",)))
    league = ReplayLeague.build(_season(stats), stats)
    played = replay(league, 1, silent, Knowledge(stats, News.REPORTS, reports=reports))
    assert "q1" not in silent.seen[2].roster
    assert played.points[2] >= stats.week_points(3)["q1"] + 30


@pytest.mark.parametrize(
    ("slots", "news", "status", "allow"),
    [
        (0, News.REPORTS, "RES", 1),
        (1, News.RESULTS, "RES", 1),
        (1, News.REPORTS, "Out", 0),
        (1, News.REPORTS, "Questionable", 1),
    ],
)
def test_nobody_goes_to_ir(slots: int, news: News, status: str, allow: int) -> None:
    listed = [] if status == "RES" else [injury(HURT, w, status) for w in (1, 2, 3, 4)]
    rosters = _reserve(1, 2, 3, 4) if status == "RES" else full_rosters()
    played, adder = _play(
        rosters, out=(1, 2, 3, 4), slots=slots, news=news, injuries=listed, allow_out=allow,
    )  # fmt: skip
    assert all(v.stash == () for v in adder.seen)
    assert played.adds == 0


def test_a_league_without_slots_replays_exactly_as_before() -> None:
    def run(league_season: LeagueSeason, stats: SeasonStats) -> SeatSeason:
        reports = make_reports([injury(HURT, 1, "Out")], _reserve(2, 3))
        known = Knowledge(stats, News.REPORTS, reports=reports)
        league = ReplayLeague.build(league_season, stats)
        return replay(league, 1, Helper(min_gain=1.0), known, second_look=True)

    stats = make_stats(missing={w: {HURT} for w in (1, 2, 3)})
    assert run(_season(stats, 0, out=1), stats) == run(make_season(stats), stats)


def test_a_player_out_goes_to_ir_where_the_league_allows_it() -> None:
    listed = [injury(HURT, w, "Out") for w in (1, 2, 3, 4)]
    played, adder = _play(full_rosters(), out=(1, 2, 3, 4), injuries=listed, allow_out=1)
    assert adder.seen[1].stash == (HURT,)
    assert played.adds == 1


def test_only_as_many_as_there_are_open_slots() -> None:
    hurt = ("r2", HURT)
    rosters = _reserve(1, 2, 3, 4, players=hurt)
    adder = Adder(wanted=("spare", "star"))
    played, _ = _play(rosters, out=(1, 2, 3, 4), strategy=adder, players=hurt)
    assert adder.seen[1].stash == ("r2",)
    assert adder.seen[2].stash == ()
    assert played.adds == 1
    two = Adder(wanted=("spare", "star"))
    played, _ = _play(rosters, out=(1, 2, 3, 4), slots=2, strategy=two, players=hurt)
    assert two.seen[1].stash == ("r2", HURT)
    assert played.adds == 2


def test_the_second_look_uses_ir_on_this_weeks_status() -> None:
    adder = Adder()
    played, _ = _play(_reserve(1, 2, 3, 4), out=(1, 2, 3, 4), strategy=adder, second_look=True)
    assert adder.seen[0].stash == ()
    assert adder.seen[1].stash == (HURT,)
    assert played.adds == 1


def test_the_helper_keeps_the_hurt_player_and_adds_the_star() -> None:
    stats = make_stats(missing={w: {HURT} for w in (1, 2, 3, 4)})
    reports = make_reports(rosters=_reserve(1, 2, 3, 4))
    known = Knowledge(stats, News.REPORTS, reports=reports)
    seen: list[SeatView] = []

    @dataclass
    class Watch:
        inner: Helper
        name: str = "watch"

        def claims(self, view: SeatView) -> Sequence[Claim]:
            seen.append(view)
            found = self.inner.claims(view)
            moves.extend(found)
            return found

    moves: list[Claim] = []
    league = ReplayLeague.build(_season(stats), stats)
    replay(league, 1, Watch(Helper(min_gain=1.0, max_moves=1)), known)
    assert moves[0].to_ir == HURT
    assert moves[0].drop is None


@pytest.mark.parametrize(
    "bad",
    [Claim("spare", None, to_ir="r12"), Claim("spare", "r9", to_ir=HURT)],
)
def test_a_claim_with_a_wrong_ir_move_is_refused(bad: Claim) -> None:
    stats = make_stats()
    league = ReplayLeague.build(_season(stats), stats)
    state = rep._Seat(set(league.initial[1]), 100)
    assert not rep._settle(league, 1, 2, bad, state, frozenset({"spare"}))
    assert state.roster == set(league.initial[1])
    assert not state.reserve


def test_the_stream_does_not_count_a_player_sent_to_ir(monkeypatch: pytest.MonkeyPatch) -> None:
    offered: list[list[str]] = []

    def record(
        week: object, spots: int, mine: list[Any], free: list[Any], now: object
    ) -> list[Any]:
        offered.append([c.player_id for c in mine])
        return []

    class Base(Helper):
        def claims(self, view: SeatView) -> Sequence[Claim]:
            return [Claim("new", None, to_ir="d1")]

    stats = replace(make_stats(), positions={"d1": Position.DEF, "new": Position.DEF})
    view = SeatView(
        1, (1,), frozenset({"d1"}), frozenset({"new"}), None, 1, (), stats.positions,
        Knowledge(stats),
    )  # fmt: skip
    monkeypatch.setattr(stream_replay, "picks", record)
    monkeypatch.setattr(stream_replay, "WeekLines", lambda games, before: None)
    game_ = SimpleNamespace(kickoff=datetime(2025, 9, 7, tzinfo=UTC))
    lines: Any = {1: {"AAA": game_}}
    stream_replay.StreamingHelper(lines, base=Base()).claims(view)
    assert offered == [["new"]]


def _dropped_by_the_real_manager() -> dict[tuple[int, int], list[str]]:
    """Seat 1's real manager has ``w9`` where the replay has the hurt player, so only the
    replay's IR keeps him off the free agents."""
    return {(1, w): [p if p != HURT else "w9" for p in DRAFT[1]] for w in range(1, WEEKS + 1)}


def test_our_ir_player_is_never_free_and_rivals_cannot_start_him(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    held: dict[int, frozenset[str]] = {}
    real = rep._season

    def keep(*args: Any) -> SeatSeason:
        held.update(args[4])
        return real(*args)

    monkeypatch.setattr(rep, "_season", keep)
    stats = make_stats(missing={w: {HURT} for w in (1, 2, 3, 4)})
    season = make_season(stats, settings=_settings(), rosters=_dropped_by_the_real_manager())
    known = Knowledge(stats, News.REPORTS, reports=make_reports(rosters=_reserve(1, 2, 3, 4)))
    adder = Adder()
    replay(ReplayLeague.build(season, stats), 1, adder, known, second_look=True)
    after = adder.seen[3:]  # once he is in IR (week 2's second look on)
    assert after
    assert all(HURT not in v.roster and HURT not in v.free for v in after)
    assert all(HURT in held[w] for w in (2, 3, 4))


def test_the_one_who_makes_room_for_a_returning_player_stays_on_the_team() -> None:
    rosters = full_rosters({(HURT, 1): "RES", (HURT, 2): "RES", ("r2", 3): "RES", ("r2", 4): "RES"})
    stats = make_stats(missing={1: {HURT}, 2: {HURT}, 3: {"r2"}, 4: {"r2"}})
    known = Knowledge(stats, News.REPORTS, reports=make_reports(rosters=rosters))
    season = make_season(
        stats,
        settings=_settings(),
        rosters={
            (1, w): [p if p not in (HURT, "r2") else f"{p[0]}1{p[1]}" for p in DRAFT[1]]
            for w in range(1, WEEKS + 1)
        },
    )
    adder = Adder()
    replay(ReplayLeague.build(season, stats), 1, adder, known)
    fourth = adder.seen[3]
    assert HURT in fourth.roster
    assert "r2" not in fourth.roster
    assert "r2" not in fourth.free
    assert len(fourth.roster) == 6


@pytest.mark.parametrize(("status", "sits"), [("RES", True), ("Out", False)])
def test_only_a_player_not_on_reserve_must_be_under_even_to_play(status: str, sits: bool) -> None:
    """He played every week, so the model gives him a good chance for the next one: a
    reserve player goes to IR all the same, one listed Out does not."""
    listed = [injury(HURT, 1, "Out")] if status == "Out" else []
    rosters = _reserve(1) if status == "RES" else full_rosters()
    _, adder = _play(rosters, out=(), injuries=listed, allow_out=1)
    stats = make_stats()
    known = Knowledge(stats, News.REPORTS, reports=make_reports(listed, rosters))
    assert known.plays(HURT, 2) >= rep.SITS_BELOW
    assert adder.seen[1].stash == ((HURT,) if sits else ())


def _view(roster: set[str], cap: int, locked: dict[str, RosterSlot] | None = None) -> SeatView:
    stats = make_stats()
    return SeatView(
        2, (2,), frozenset(roster), frozenset(), None, cap, (), stats.positions,
        Knowledge(stats), locked=locked or {},
    )  # fmt: skip


def test_the_drop_for_a_second_return_is_never_the_first_one_back() -> None:
    offered: list[set[str]] = []

    def cheapest(_view: SeatView, roster: set[str]) -> str:
        offered.append(set(roster))
        return min(roster - {"q1", "q2"})

    view, done = activate(_view({"r1", "r2"}, 2), ["q1", "q2"], (), 0, lambda _: True, cheapest)
    assert offered == [{"r1", "r2", "q1"}, {"r2", "q2"}]
    assert [a.drop for a in done] == ["r1", "r2"]
    assert view.roster == {"q1", "q2"}


def test_a_locked_starter_is_not_sent_to_ir() -> None:
    view = _view({"r1", "r2"}, 2, {"r1": RosterSlot.RB})
    after, [done] = activate(view, ["q1"], ["r1", "r2"], 0, lambda _: True, lambda _v, _r: None)
    assert done.to_ir == "r2"
    assert after.roster == {"r1", "q1"}
