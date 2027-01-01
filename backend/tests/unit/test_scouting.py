"""The pre-draft scouting report: which habits are shown, and what each says."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from importlib import resources
from pathlib import Path

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.adp import REFERENCE_TEAMS, AdpEntry, AdpTable
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import LikelyPick, UpcomingPickOutlook
from ontheclock.scouting import measures
from ontheclock.scouting.repeatability import (
    MIN_R,
    correlation,
    pair_up,
    passes,
    summarise_draft,
)
from ontheclock.scouting.report import (
    Leaguemate,
    LeaguemateReport,
    build_report,
    habit_text,
    shown_measures,
    table_for,
)
from ontheclock.sessions.habits import manager_drafts

QB, RB, WR, TE, K, DEF = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K,
                          Position.DEF)  # fmt: skip
TEAMS = 4
ROUNDS = 8
# The order each team fills its roster, one position a round. Team 1 takes K and D/ST
# early; the rest wait.
PLANS = {
    1: [RB, K, DEF, WR, QB, TE, RB, WR],
    2: [RB, WR, RB, WR, QB, TE, K, DEF],
    3: [WR, RB, WR, QB, RB, TE, DEF, K],
    4: [RB, RB, WR, WR, TE, QB, K, DEF],
}
NFL = ["KC", "BUF", "DAL", "SF"]


def corpus_draft(
    season: str,
    managers: Mapping[int, str | None],
    *,
    plans: dict[int, list[Position]] | None = None,
    kept: dict[int, int] | None = None,
) -> CorpusDraft:
    """A finished 4-team, 8-round snake draft; each team follows its plan. ``kept``:
    team -> number of its first picks that were keepers."""
    plans = plans or PLANS
    kept = kept or {}
    picks: list[CorpusPick] = []
    for round_no in range(1, ROUNDS + 1):
        order = range(1, TEAMS + 1) if round_no % 2 else range(TEAMS, 0, -1)
        for team in order:
            number = len(picks) + 1
            picks.append(
                CorpusPick(
                    pick_no=number,
                    round=round_no,
                    team=team,
                    player_id=f"{season}-{number}",
                    position=plans[team][round_no - 1],
                    nfl_team=NFL[(team + round_no) % len(NFL)],
                    is_keeper=round_no <= kept.get(team, 0),
                )
            )
    return CorpusDraft(
        platform="sleeper",
        draft_hash=f"d{season}",
        league_hash=f"l{season}",
        season=season,
        draft_type=DraftType.SNAKE,
        league_kind=LeagueKind.REDRAFT,
        teams=TEAMS,
        rounds=ROUNDS,
        roster_slots={
            RosterSlot.QB: 1,
            RosterSlot.RB: 2,
            RosterSlot.WR: 2,
            RosterSlot.TE: 1,
            RosterSlot.K: 1,
            RosterSlot.DEF: 1,
        },
        team_managers=dict(managers),
        picks=tuple(picks),
    )


SEATS = {1: "ann", 2: "bob", 3: "cat", 4: "dan"}
MATES = [
    Leaguemate(f"r{slot}", account, f"Team of {account}", slot) for slot, account in SEATS.items()
]


def adp_book(*seasons: str) -> AdpBook:
    """Every player's ADP is his pick number less one round: everybody reaches by a
    round, except team 1's picks, which went 3 rounds early."""
    tables = {}
    for season in seasons:
        draft = corpus_draft(season, SEATS)
        entries = []
        for pick in draft.picks:
            ahead = 3 * TEAMS if pick.team == 1 else TEAMS
            # ADP is kept in 12-team pick units.
            adp = (pick.pick_no + ahead) * REFERENCE_TEAMS / TEAMS
            entries.append(AdpEntry(player_id=pick.player_id, adp=adp, sd=1.0, drafted_share=1.0))
        tables[season] = AdpTable(key=season, drafts=10, entries=tuple(entries))
    return AdpBook(tables)


# ------------------------------------------------------------- the cut-off


def test_the_bar_is_r_of_at_least_point_three_with_an_interval_above_zero() -> None:
    assert MIN_R == 0.3
    assert passes(0.3, 0.01)
    assert passes(0.5, 0.2)
    assert not passes(0.299, 0.2)
    assert not passes(0.4, 0.0)  # the interval reaches zero
    assert not passes(0.4, -0.1)
    assert not passes(math.nan, 0.2)


def test_the_shipped_table_decides_what_is_shown() -> None:
    raw = json.loads(
        resources.files("ontheclock.scouting").joinpath("repeatability.json").read_text()
    )
    assert raw["min_r"] == MIN_R
    for history, rows in raw["tables"].items():
        shown = {m.key for m in shown_measures(int(history))}
        for row in rows:
            if row["key"] in {m.key for m in measures.MEASURES}:
                assert (row["key"] in shown) == passes(row["r"], row["low"]), row
    # As measured (12-16): one season shows K and D/ST timing; two add reaching.
    assert {m.key for m in shown_measures(1)} == {"first_k", "first_def"}
    assert {m.key for m in shown_measures(2)} == {"first_k", "first_def", "adp_gap"}


def test_a_manager_is_read_with_the_deepest_table_their_history_reaches() -> None:
    assert table_for(1) is table_for(0)
    assert table_for(2) is table_for(3) is table_for(9)
    assert table_for(1) is not table_for(2)


# ------------------------------------------------------------------ measures


def test_measures_read_one_managers_side() -> None:
    sides = manager_drafts(corpus_draft("2026", SEATS), adp_book("2026"))
    assert measures.first_k(sides[1]) == 2
    assert measures.first_def(sides[1]) == 3
    assert measures.first_qb(sides[3]) == 4
    assert measures.opening_rbs(sides[4]) == 2
    # Team 1 reached three rounds on every pick; team 2 one round.
    assert measures.adp_gap(sides[1]) == pytest.approx(3.0)
    assert measures.adp_gap(sides[2]) == pytest.approx(1.0)
    assert measures.reach_rate(sides[1]) == 1.0
    assert measures.reach_rate(sides[2]) == 0.0
    # A position never taken counts as one round past the end.
    no_te = {**PLANS, 2: [RB, WR, RB, WR, QB, RB, K, DEF]}
    side = manager_drafts(corpus_draft("2026", SEATS, plans=no_te), None)[2]
    assert measures.first_te(side) == ROUNDS + 1
    assert measures.adp_gap(side) is None  # no ADP: can't say


def test_kept_players_are_apart_from_the_picks() -> None:
    sides = manager_drafts(corpus_draft("2026", SEATS, kept={2: 2}), None)
    assert len(sides[2].kept) == 2
    assert all(not p.is_keeper for p in sides[2].picks)
    assert measures.kept(sides[2]) == 2


# ------------------------------------------------------------ repeatability


def test_values_are_read_against_the_rest_of_the_draft() -> None:
    seen = summarise_draft(corpus_draft("2026", SEATS), None, measures.MEASURES)
    assert seen is not None
    # Team 1's K in round 2; the others' in rounds 7, 8, 7: 2 - 22/3.
    assert seen.values["ann"]["first_k"] == pytest.approx(2 - 22 / 3)
    assert "kept" not in seen.values["ann"]  # nobody kept anyone


def test_seasons_pair_up_only_within_the_same_league() -> None:
    other = {1: "x1", 2: "x2", 3: "x3", 4: "ann"}
    drafts = [
        summarise_draft(corpus_draft("2025", SEATS), None, measures.MEASURES),
        summarise_draft(corpus_draft("2026", SEATS), None, measures.MEASURES),
        # Another league with one of the same managers: not her league's season.
        summarise_draft(corpus_draft("2025", other), None, measures.MEASURES),
    ]
    pairs = pair_up([d for d in drafts if d is not None])
    assert pairs.league_pairs == 1
    assert pairs.manager_pairs == 4
    assert len(pairs.xs["first_k"]) == 4
    # Two seasons of history need three seasons.
    assert pair_up([d for d in drafts if d is not None], seasons=2).league_pairs == 0
    # With only the other league the season before, nobody is paired: one shared manager
    # of four is another league (a manager's drafts in two leagues would inflate r).
    alone = [d for d in (drafts[1], drafts[2]) if d is not None]
    assert pair_up(alone).league_pairs == 0
    half = {1: "x1", 2: "x2", 3: "ann", 4: "bob"}
    with_half = summarise_draft(corpus_draft("2025", half), None, measures.MEASURES)
    assert with_half is not None
    assert drafts[1] is not None
    assert pair_up([drafts[1], with_half]).league_pairs == 1  # half shared: same league


def test_the_correlation_resamples_leagues() -> None:
    xs = [0.0, 1.0, 2.0, 3.0, 0.0, 1.0, 2.0, 3.0]
    ys = [0.1, 0.9, 2.2, 2.8, 0.2, 1.1, 1.8, 3.1]
    r, low, high = correlation(xs, ys, [0, 0, 0, 0, 1, 1, 1, 1])
    assert r > 0.95
    assert low <= r <= high
    assert math.isnan(correlation([1.0, 1.0, 1.0], [1.0, 2.0, 3.0], [0, 1, 2])[0])


# ------------------------------------------------------------------ the report


def _mate(report_mates: tuple[LeaguemateReport, ...], manager_id: str) -> LeaguemateReport:
    return next(m for m in report_mates if m.manager_id == manager_id)


def test_one_season_shows_k_and_def_with_low_confidence() -> None:
    report = build_report("sleeper", MATES, [corpus_draft("2026", SEATS)], adp_book("2026"))
    ann = _mate(report.leaguemates, "r1")
    assert ann.seasons == 1
    assert ann.confidence == "low"
    assert ann.confidence_text == "1 season: low confidence"
    assert [h.key for h in ann.habits] == ["first_k", "first_def"]
    k = ann.habits[0]
    assert (k.value, k.drafts) == (2.0, 1)
    assert k.league == pytest.approx(22 / 3, abs=0.01)
    assert k.text.startswith("Takes a kicker earlier than the league: round 2.0 vs round 7.3")
    # Everything else is named, without a value, as no pattern (keepers: none kept).
    assert "First QB (round)" in ann.no_pattern
    assert "Rounds ahead of ADP (rounds 1-8)" in ann.no_pattern
    assert "Players kept" not in ann.no_pattern
    assert report.seasons_read == ("2026",)


def test_two_seasons_add_reaching() -> None:
    drafts = [corpus_draft("2025", SEATS), corpus_draft("2026", SEATS)]
    report = build_report("sleeper", MATES, drafts, adp_book("2025", "2026"))
    ann = _mate(report.leaguemates, "r1")
    assert ann.confidence == "medium"
    keys = [h.key for h in ann.habits]
    assert keys == ["first_k", "first_def", "adp_gap"]
    reach = ann.habits[2]
    assert reach.drafts == 2
    assert reach.value == pytest.approx(3.0)
    assert reach.league == pytest.approx(1.0)
    assert reach.text.startswith("Reaches ahead of ADP more than the league")
    assert report.seasons_read == ("2026", "2025")


def test_a_manager_is_matched_by_account_not_by_team_or_seat() -> None:
    # Last year ann sat in seat 3 and had another team name: she is still matched.
    moved = {1: "cat", 2: "bob", 3: "ann", 4: "dan"}
    report = build_report("sleeper", MATES, [corpus_draft("2026", moved)], None)
    ann = _mate(report.leaguemates, "r1")
    cat = _mate(report.leaguemates, "r3")
    assert ann.habits[0].value == 8.0  # seat 3's kicker came in round 8
    assert cat.habits[0].value == 2.0
    # A new manager in the league has no past drafts, whatever seat they took.
    newcomer = [*MATES[:3], Leaguemate("r4", "eve", None, 4)]
    eve = _mate(
        build_report("sleeper", newcomer, [corpus_draft("2026", SEATS)], None).leaguemates, "r4"
    )
    assert (eve.seasons, eve.confidence, eve.habits, eve.no_pattern) == (0, "none", (), ())
    assert eve.confidence_text == "No past drafts in this league"
    assert eve.team_name == "Team 4"  # no team name: the seat


def test_excluded_managers_are_never_shown_or_counted() -> None:
    report = build_report("sleeper", MATES, [corpus_draft("2026", SEATS)], None, excluded={"ann"})
    assert [m.manager_id for m in report.leaguemates] == ["r2", "r3", "r4"]
    bob = _mate(report.leaguemates, "r2")
    # The league's average leaves ann's round-2 kicker out: teams 3 and 4 took theirs
    # in rounds 8 and 7.
    assert bob.habits[0].league == pytest.approx(7.5)
    assert "ann" not in report.model_dump_json()


def test_names_are_team_names_only() -> None:
    report = build_report("sleeper", MATES, [corpus_draft("2026", SEATS)], None)
    assert [m.team_name for m in report.leaguemates] == [
        "Team of ann",
        "Team of bob",
        "Team of cat",
        "Team of dan",
    ]
    dumped = report.model_dump()
    assert "account" not in json.dumps(dumped)


def test_predicted_picks_go_to_their_manager_by_round() -> None:
    likely = (LikelyPick(player_id="p", name="P", position=RB, probability=0.4),)
    early = [
        UpcomingPickOutlook(pick_no=n, manager_id=f"r{slot}", team_slot=slot, likely=likely)
        for n, slot in ((1, 1), (2, 2), (3, 3), (4, 4), (5, 4), (6, 3), (7, 2), (8, 1))
    ]
    report = build_report(
        "sleeper", MATES, [corpus_draft("2026", SEATS)], None, early=early, early_rounds=2
    )
    ann = _mate(report.leaguemates, "r1")
    assert [(p.pick_no, p.round) for p in ann.early_picks] == [(1, 1), (8, 2)]
    assert report.early_rounds == 2
    assert build_report("sleeper", MATES, [], None, early_rounds=2).early_rounds == 0


def test_only_one_draft_a_season_is_read() -> None:
    drafts = [corpus_draft("2026", SEATS), corpus_draft("2026", SEATS), corpus_draft("2025", SEATS)]
    report = build_report("sleeper", MATES, drafts, None)
    assert _mate(report.leaguemates, "r1").seasons == 2


def test_at_most_three_seasons_are_read_newest_first() -> None:
    drafts = [corpus_draft(str(season), SEATS) for season in (2022, 2023, 2024, 2025)]
    report = build_report("sleeper", MATES, drafts, None)
    assert report.seasons_read == ("2025", "2024", "2023")
    assert _mate(report.leaguemates, "r1").seasons == 3


def test_a_draft_that_cant_be_used_is_named_with_why() -> None:
    auction = corpus_draft("2026", SEATS).model_copy(update={"draft_type": DraftType.AUCTION})
    short = corpus_draft("2025", SEATS)
    short = short.model_copy(update={"picks": short.picks[:-1]})
    good = corpus_draft("2024", SEATS)
    report = build_report("espn", MATES, [auction, short, good], None)
    assert [(u.season, u.why) for u in report.unused] == [
        ("2026", "auction"),
        ("2025", "incomplete"),
    ]
    assert report.seasons_read == ("2024",)
    assert build_report("espn", MATES, [good], None).unused == ()


@pytest.mark.parametrize(
    ("value", "league", "start"),
    [
        (10.0, 10.2, "Takes a kicker about when the league does"),
        (13.0, 10.0, "Takes a kicker later than the league"),
    ],
)
def test_habit_wording(value: float, league: float, start: str) -> None:
    assert habit_text("first_k", value, league, 1).startswith(start)
    assert habit_text("first_k", value, league, 1).endswith("1 draft")
    assert habit_text("adp_gap", -1.0, 0.5, 2).startswith("Lets players fall past ADP")
    assert habit_text("adp_gap", 0.6, 0.5, 2).startswith("Picks close to ADP")
    # A quarter round (half of SAME) away from the league already reads as a habit.
    assert habit_text("adp_gap", 0.8, 0.5, 2).startswith("Reaches ahead of ADP")
    assert habit_text("adp_gap", 0.2, 0.5, 2).startswith("Lets players fall past ADP")
    assert habit_text("adp_gap", 0.74, 0.5, 2).startswith("Picks close to ADP")


_LIMITS = Path(__file__).parents[3] / "clients" / "tests" / "fixtures" / "habit-limits.json"
_SAYS = {
    ("first", "earlier"): "earlier than the league",
    ("first", "later"): "later than the league",
    ("first", "same"): "about when the league does",
    ("adp_gap", "reaches"): "Reaches ahead of ADP",
    ("adp_gap", "falls"): "Lets players fall past ADP",
    ("adp_gap", "same"): "Picks close to ADP",
}


@pytest.mark.parametrize("case", json.loads(_LIMITS.read_text()))
def test_habit_limits_match_the_scouting_row(case: dict[str, object]) -> None:
    """The closed row's short words (clients/src/scouting/short-habit.ts) use these
    limits too: the shared list is checked on both sides."""
    key = str(case["key"])
    kind = "adp_gap" if key == "adp_gap" else "first"
    text = habit_text(key, float(str(case["value"])), float(str(case["league"])), 1)
    assert _SAYS[kind, str(case["says"])] in text
