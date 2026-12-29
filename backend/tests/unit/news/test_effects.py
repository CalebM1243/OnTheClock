"""From an event to an adjusted stat line: the full path, and every bound on it."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.news import effects as fx
from ontheclock.news.effects import (
    ALREADY_PRICED,
    NO_REFERENCE,
    STRUCTURAL,
    Adjusted,
    Effect,
    EffectError,
    EffectMap,
    Snapshot,
    adjust,
    default_effects,
    load_effects,
    parse_effects,
    valid_keys,
)
from ontheclock.news.events import Confidence, Event, parse_event

URL = "https://example.org/source"
QUOTE = "a quote long enough to cite"
STATS = {
    "gp": 16.0,
    "rec_tgt": 120.0,
    "rec": 80.0,
    "rec_yd": 960.0,
    "rec_td": 6.0,
    "pts_ppr": 220.0,
    "adp_ppr": 30.0,
    "rec_pct": 0.66,
}


def event(kind: str, detail: str | None = None, confidence: str = "high", **extra: Any) -> Event:
    fields: dict[str, Any] = {
        "class": kind,
        "player_id": "4881",
        "player_name": "Jordan Example",
        "confidence": confidence,
        "evidence": [{"seq": 1, "url": URL, "quote": QUOTE + str(len(extra) + len(kind))}],
    }
    if detail is not None:
        fields["detail"] = detail
    return parse_event(fields | extra)


FITTED = EffectMap(
    "test fit",
    {
        "injury:out_long": Effect(games_share=0.4),
        "injury:out_short": Effect(games_share=0.85),
        "role_change:up": Effect(volume=1.2),
        "role_change:down": Effect(volume=0.8, cap=0.1),
    },
)


# news known on 1 August; Sleeper had 220 points for him the week before
WHEN = datetime(2027, 8, 1, 12, 0, tzinfo=UTC)
BEFORE = [Snapshot(WHEN - timedelta(days=3), 220.0)]


def run(
    stats: dict[str, float],
    events: list[Event],
    effects: EffectMap | None = FITTED,
    history: list[Snapshot] | None = None,
    known: dict[str, datetime] | None = None,
    **options: Any,
) -> Adjusted:
    return adjust(
        stats,
        "4881",
        events,
        effects,
        known={e.id: WHEN for e in events} if known is None else known,
        history=BEFORE if history is None else history,
        **options,
    )


def reasons(out: Adjusted) -> list[str]:
    return [s.reason for s in out.skipped]


def test_a_season_ending_injury_needs_no_snapshot() -> None:
    out = adjust(STATS, "4881", [event("injury", "out_for_season")], EffectMap())
    assert out.factor == 0.0
    assert out.stats["rec_yd"] == 0.0
    assert out.stats["pts_ppr"] == 0.0
    assert out.stats["gp"] == 16.0  # Sleeper's constant, left as it came
    assert out.stats["adp_ppr"] == 30.0  # not a season count
    assert out.stats["rec_pct"] == 0.66
    assert out.changed
    assert out.skipped == ()


@pytest.mark.parametrize(
    "mapped",
    [EffectMap(), EffectMap("x", {"retirement": Effect(games_share=0.0)})],
)
def test_a_retirement_moves_nothing_and_is_reported(mapped: EffectMap) -> None:
    out = run(STATS, [event("retirement")], mapped)
    assert not out.changed
    assert out.factor == 1.0
    assert out.stats == STATS
    assert reasons(out) == ["unpriced: no effect for this class"]


def test_a_retirement_beside_a_priced_injury_changes_nothing_extra() -> None:
    injury = event("injury", "out_long")
    alone = run(STATS, [injury])
    both = run(STATS, [injury, event("retirement")])
    assert both.stats == alone.stats
    assert both.applied == alone.applied
    assert reasons(both) == ["unpriced: no effect for this class"]


def test_a_season_ending_event_covers_the_others() -> None:
    events = [event("injury", "out_for_season"), event("suspension", games=6)]
    out = run(STATS, events)
    assert out.factor == 0.0
    assert [a.key for a in out.applied] == ["injury:out_for_season"]
    assert reasons(out) == ["no games left after another event"]


def test_structural_effects_cannot_be_overridden_by_a_map() -> None:
    mapped = EffectMap("x", {"injury:out_for_season": Effect(games_share=1.0)})
    assert run(STATS, [event("injury", "out_for_season")], mapped).stats["pts_ppr"] == 0.0
    assert set(STRUCTURAL) == {"injury:out_for_season"}


def test_sleeper_has_not_moved_so_the_full_cut_applies() -> None:
    out = run(STATS, [event("injury", "out_long")])
    assert out.factor == pytest.approx(0.4)
    assert out.stats["pts_ppr"] == pytest.approx(88.0)
    assert out.stats["rec_tgt"] == pytest.approx(48.0)
    assert out.stats["rec_pct"] == 0.66
    assert out.applied[0].games == 0.4
    assert STATS["pts_ppr"] == 220.0  # the input is not changed


def test_sleeper_moved_part_way_so_the_line_is_cut_to_the_target() -> None:
    now = STATS | {"pts_ppr": 110.0, "rec_yd": 480.0}
    out = run(now, [event("injury", "out_long")])
    assert out.factor == pytest.approx(88.0 / 110.0)
    assert out.stats["pts_ppr"] == pytest.approx(88.0)
    assert out.stats["rec_yd"] == pytest.approx(480.0 * 0.8)


@pytest.mark.parametrize("current", [88.0, 50.0, 0.0])
def test_sleeper_cut_as_far_or_further_so_nothing_changes(current: float) -> None:
    now = STATS | {"pts_ppr": current}
    out = run(now, [event("injury", "out_long")])
    assert out.stats == now
    assert not out.changed
    assert out.factor == 1.0
    assert reasons(out) == [ALREADY_PRICED]


@pytest.mark.parametrize(
    "history",
    [
        [],
        [Snapshot(WHEN, 220.0)],  # taken when the news was fetched: not "before"
        [Snapshot(WHEN - timedelta(hours=23), 220.0)],  # within a day: may hold the cut
        [Snapshot(WHEN + timedelta(days=1), 220.0)],
        [Snapshot(WHEN - timedelta(days=14, seconds=1), 220.0)],
        [Snapshot(WHEN - timedelta(days=1), 0.0)],
    ],
)
def test_no_snapshot_from_before_the_news_moves_nothing(history: list[Snapshot]) -> None:
    out = run(STATS, [event("injury", "out_long")], history=history)
    assert out.stats == STATS
    assert reasons(out) == [NO_REFERENCE]


def test_the_window_reaches_back_fourteen_days_exactly() -> None:
    edge = [Snapshot(WHEN - timedelta(days=14), 220.0)]
    assert run(STATS, [event("injury", "out_long")], history=edge).changed


def test_the_window_ends_a_day_before_the_news_exactly() -> None:
    edge = [Snapshot(WHEN - timedelta(days=1), 220.0)]
    assert run(STATS, [event("injury", "out_long")], history=edge).changed


def test_a_later_snapshot_is_never_the_reference() -> None:
    history = [*BEFORE, Snapshot(WHEN + timedelta(days=1), 999.0)]
    out = run(STATS, [event("injury", "out_long")], history=history)
    assert out.stats["pts_ppr"] == pytest.approx(88.0)


def test_the_reference_is_the_highest_points_of_the_window() -> None:
    history = [
        Snapshot(WHEN - timedelta(days=10), 250.0),
        Snapshot(WHEN - timedelta(days=1), 150.0),
    ]
    out = run(STATS, [event("injury", "out_long")], history=history)
    assert out.stats["pts_ppr"] == pytest.approx(100.0)


def test_several_events_share_the_reference_before_the_earliest() -> None:
    injury = event("injury", "out_long")
    ban = event("suspension", games=6)
    early = WHEN - timedelta(days=20)
    history = [
        Snapshot(early - timedelta(days=1), 220.0),
        Snapshot(WHEN - timedelta(days=1), 500.0),  # after the injury was known
    ]
    out = run(STATS, [injury, ban], history=history, known={injury.id: early, ban.id: WHEN})
    assert out.stats["pts_ppr"] == pytest.approx(220.0 * 0.4 * 11 / 17)
    assert len(out.applied) == 2


def test_an_event_of_unknown_time_is_not_priced() -> None:
    injury = event("injury", "out_long")
    ban = event("suspension", games=6)
    out = run(STATS, [injury, ban], known={ban.id: WHEN})
    assert [a.key for a in out.applied] == ["suspension"]
    assert reasons(out) == [NO_REFERENCE]
    assert adjust(STATS, "4881", [injury], FITTED, history=BEFORE).stats == STATS


def test_a_six_game_suspension_on_an_unmoved_170_point_line_gives_110() -> None:
    stats = STATS | {"pts_ppr": 170.0}
    out = run(stats, [event("suspension", games=6)], history=[Snapshot(BEFORE[0].taken_at, 170.0)])
    assert out.stats["pts_ppr"] == pytest.approx(110.0)
    assert out.applied[0].games == pytest.approx(11 / 17)
    assert out.stats["gp"] == 16.0


def test_a_whole_season_suspension_leaves_nothing() -> None:
    out = run(STATS, [event("suspension", games=17)])
    assert out.stats["pts_ppr"] == 0.0


def test_a_fitted_volume_factor_moves_toward_the_lowest_earlier_points() -> None:
    history = [
        Snapshot(WHEN - timedelta(days=5), 220.0),
        Snapshot(WHEN - timedelta(days=1), 250.0),
    ]
    out = run(STATS, [event("role_change", "up")], history=history)
    assert out.stats["rec_yd"] == pytest.approx(960 * 1.2)
    moved = run(STATS | {"pts_ppr": 300.0}, [event("role_change", "up")], history=history)
    assert reasons(moved) == [ALREADY_PRICED]  # Sleeper raised him past the target


def test_a_games_share_and_a_volume_factor_multiply() -> None:
    out = run(STATS, [event("injury", "out_short"), event("role_change", "up")])
    assert out.stats["pts_ppr"] == pytest.approx(220 * 0.85 * 1.2)


def test_the_cap_beside_an_effect_bounds_it() -> None:
    out = run(STATS, [event("role_change", "down")])  # volume 0.8, cap 0.1
    assert out.factor == pytest.approx(0.9)
    wide = EffectMap("x", {"role_change:up": Effect(volume=1.5, cap=0.25)})
    assert run(STATS, [event("role_change", "up")], wide).factor == pytest.approx(1.25)


def test_the_total_volume_stays_inside_the_hard_bounds() -> None:
    many = EffectMap(
        "x", {"role_change:up": Effect(volume=1.5), "rookie_role:rotation": Effect(volume=1.5)}
    )
    events = [event("role_change", "up"), event("rookie_role", "rotation")]
    assert run(STATS, events, many).factor == pytest.approx(fx.VOLUME_HIGH)
    now = STATS | {"pts_ppr": 100.0}  # far below his earlier points: still at most 1.5 times
    assert run(now, events, many).factor == pytest.approx(fx.VOLUME_HIGH)
    low = EffectMap(
        "x", {"role_change:down": Effect(volume=0.5), "rookie_role:depth": Effect(volume=0.5)}
    )
    events = [event("role_change", "down"), event("rookie_role", "depth")]
    assert run(STATS, events, low).factor == pytest.approx(fx.VOLUME_LOW)


def test_unpriced_classes_move_nothing_and_say_so() -> None:
    out = run(STATS, [event("camp_report", "positive")])
    assert out.stats == STATS
    assert not out.changed
    assert reasons(out) == ["unpriced: no effect for this class"]
    empty = run(STATS, [event("injury", "out_long")], EffectMap())
    assert empty.stats == STATS
    assert len(empty.skipped) == 1


def test_the_packaged_fit_is_used_when_no_map_is_given() -> None:
    mapped = default_effects()
    assert set(mapped.effects) == {"injury:out_short", "injury:out_long"}
    assert mapped.effects["injury:out_short"] == Effect(games_share=0.659)
    assert mapped.effects["injury:out_long"] == Effect(games_share=0.61)
    assert "n=56" in mapped.fitted_on
    assert "n=20" in mapped.fitted_on
    out = run(STATS, [event("injury", "out_long")], None)
    assert out.factor == pytest.approx(0.61)
    back = run(STATS, [event("injury", "back_by_week_1")], None)
    assert not back.changed


def test_a_class_wide_effect_prices_every_detail_unless_one_is_named() -> None:
    mapped = EffectMap(
        "x", {"camp_report": Effect(volume=1.05), "camp_report:negative": Effect(volume=0.9)}
    )
    assert run(STATS, [event("camp_report", "positive")], mapped).factor == pytest.approx(1.05)
    assert run(STATS, [event("camp_report", "negative")], mapped).factor == pytest.approx(0.9)


def test_low_confidence_is_reported_and_moves_nothing_by_default() -> None:
    low = event("injury", "out_for_season", confidence="low")
    out = run(STATS, [low])
    assert out.stats == STATS
    assert reasons(out) == ["confidence below medium"]
    medium = event("injury", "out_for_season", confidence="medium")
    assert run(STATS, [medium]).factor == 0.0
    assert run(STATS, [low], minimum=Confidence.LOW).factor == 0.0
    assert run(STATS, [medium], minimum=Confidence.HIGH).stats == STATS


def test_conflicting_reports_of_one_class_price_nothing() -> None:
    reports = [event("injury", "out_for_season"), event("injury", "back_by_week_1")]
    out = run(STATS, reports)
    assert out.stats == STATS
    assert reasons(out) == ["conflicting reports of the same class"] * 2
    other = run(STATS, [*reports, event("role_change", "up")])
    assert other.factor == pytest.approx(1.2)  # the other class still prices
    games = [event("suspension", games=2), event("suspension", games=6)]
    assert run(STATS, games).stats == STATS


def test_the_same_report_twice_counts_once_and_other_players_do_not_count() -> None:
    twice = [event("injury", "out_long"), event("injury", "out_long")]
    assert run(STATS, twice).factor == pytest.approx(0.4)
    again = [event("injury", "out_long", player_id="4881"), event("injury", "out_long")]
    assert len(run(STATS, again).applied) == 1
    elsewhere = event("injury", "out_for_season", player_id="1")
    assert run(STATS, [elsewhere]).stats == STATS
    assert run(STATS, []).stats == STATS


# ------------------------------------------------------------------ the effect map file


def doc(**changes: Any) -> str:
    base: dict[str, Any] = {"version": 1, "fitted_on": "2015-2025 nflverse injuries", "effects": {}}
    return json.dumps(base | changes)


def test_a_map_is_read_with_its_provenance() -> None:
    text = doc(
        effects={
            "injury:out_long": {"games_share": 0.4},
            "role_change": {"volume": 1.1, "cap": 0.2},
        }
    )
    mapped = parse_effects(text)
    assert mapped.fitted_on == "2015-2025 nflverse injuries"
    assert mapped.effects["injury:out_long"] == Effect(games_share=0.4)
    assert mapped.effects["role_change"] == Effect(volume=1.1, cap=0.2)
    assert parse_effects(doc()).effects == {}


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        "[]",
        json.dumps({"version": 1, "effects": {}}),
        doc(version=2),
        doc(fitted_on=""),
        doc(fitted_on=3),
        doc(fitted_on="x" * 401),
        doc(effects=[]),
        doc(effects={"injury:maybe": {"games_share": 0.5}}),
        doc(effects={"injury:out_for_season": {"games_share": 1.0}}),
        doc(effects={"retirement": {"games_share": 1.0}}),
        doc(effects={"injury:out_long": {"games_share": 1.5}}),
        doc(effects={"injury:out_long": {"games_share": -0.1}}),
        doc(effects={"role_change:up": {"volume": 1.6}}),
        doc(effects={"role_change:up": {"volume": 0.4}}),
        doc(effects={"role_change:up": {"volume": 1.1, "cap": 0.6}}),
        doc(effects={"role_change:up": {"volume": "1.1"}}),
        doc(effects={"role_change:up": {"volume": True}}),
        doc(effects={"role_change:up": {"volume": float("nan")}}),
        doc(effects={"role_change:up": {"volume": 1.1, "note": "x"}}),
        doc(effects={"role_change:up": 1.1}),
        doc(extra=1),
    ],
)
def test_anything_unexpected_refuses_the_whole_map(bad: str) -> None:
    with pytest.raises(EffectError):
        parse_effects(bad)


def test_a_map_that_prices_retirement_says_why_it_is_refused() -> None:
    with pytest.raises(EffectError, match="retirement is not priced"):
        parse_effects(doc(effects={"retirement": {"games_share": 0.0}}))


def test_the_hard_bounds_are_inclusive() -> None:
    entries = {
        "role_change:up": {"volume": 1.5, "cap": 0.5},
        "role_change:down": {"volume": 0.5},
        "injury:out_long": {"games_share": 1.0},
        "injury:out_short": {"games_share": 0.0},
    }
    edge = doc(effects=entries)
    assert len(parse_effects(edge).effects) == 4


def test_the_valid_keys_are_every_class_and_every_class_detail() -> None:
    keys = valid_keys()
    assert {
        "injury",
        "injury:out_long",
        "suspension",
        "retirement",
        "qb_change:new_starter",
    } <= keys
    assert "suspension:out_long" not in keys
    assert "retirement:x" not in keys


def test_a_map_file_is_read_from_disk_and_size_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "effects.json"
    path.write_text(doc(effects={"role_change:up": {"volume": 1.1}}))
    assert load_effects(path).effects["role_change:up"].volume == 1.1
    monkeypatch.setattr(fx, "MAX_EFFECT_FILE_BYTES", 10)
    with pytest.raises(EffectError, match="too large"):
        load_effects(path)


def test_the_whole_path_from_an_agent_s_text_to_an_adjusted_line() -> None:
    """What the runner does: agent JSON -> events -> effect map -> stat line."""
    from ontheclock.news.events import parse_events

    agent_output = json.dumps(
        [
            {"class": "injury", "player_id": "4881", "player_name": "Jordan Example",
             "detail": "out_long", "confidence": "high",
             "evidence": [{"seq": 1, "url": URL, "quote": "he is expected to miss 10 weeks"}]},
            {"class": "role_change", "player_id": "4881", "player_name": "Jordan Example",
             "detail": "up", "confidence": "low",
             "evidence": [{"seq": 2, "url": URL, "quote": "the coach says he is the lead"}]},
            {"class": "injury", "player_id": "4881", "player_name": "Jordan Example",
             "detail": "tomorrow", "confidence": "high",
             "evidence": [{"seq": 3, "url": URL, "quote": "an invented detail"}]},
        ]
    )  # fmt: skip
    events, rejected = parse_events(agent_output)
    assert len(events) == 2
    assert len(rejected) == 1
    mapped = parse_effects(
        doc(
            effects={
                "injury:out_long": {"games_share": 0.375},
                "role_change:up": {"volume": 1.2},
            }
        )
    )
    out = run(STATS, events, mapped)
    # the low-confidence role change did not count
    assert out.stats["rec_yd"] == pytest.approx(360.0)
    assert [a.key for a in out.applied] == ["injury:out_long"]
    assert reasons(out) == ["confidence below medium"]


def test_ranks_draft_positions_and_bye_weeks_are_never_scaled() -> None:
    stats = STATS | {
        "rank_ppr": 12.0,
        "pos_rank_ppr": 5.0,
        "pos_adp_ppr": 6.0,
        "bye_week": 9.0,
        "idp_tkl": 40.0,
        "pts_allow_7_13": 2.0,
    }
    out = adjust(stats, "4881", [event("injury", "out_for_season")], EffectMap())
    for key in ("rank_ppr", "pos_rank_ppr", "pos_adp_ppr", "bye_week", "idp_tkl", "adp_ppr"):
        assert out.stats[key] == stats[key], key
    for key in ("pts_ppr", "rec_yd", "pts_allow_7_13"):
        assert out.stats[key] == 0.0, key


def test_an_injury_of_unknown_length_is_reported_and_moves_nothing() -> None:
    unknown = event("injury", "length_unknown")
    out = run(STATS, [unknown])
    assert out.stats == STATS
    assert reasons(out) == ["unpriced: no effect for this class"]
    priced_anyway = EffectMap("x", {"injury": Effect(games_share=0.1)})
    assert run(STATS, [unknown], priced_anyway).stats == STATS


@pytest.mark.parametrize("order", [1, -1])
def test_a_report_with_a_length_is_used_over_one_without(order: int) -> None:
    named, unknown = event("injury", "out_long"), event("injury", "length_unknown")
    out = run(STATS, [named, unknown][::order])
    assert [a.event_id for a in out.applied] == [named.id]
    assert reasons(out) == ["another report names the length"]
    assert out.stats == run(STATS, [named]).stats


def test_two_named_lengths_still_conflict_beside_an_unknown_one() -> None:
    reports = [event("injury", d) for d in ("length_unknown", "out_long", "out_short")]
    out = run(STATS, reports)
    assert out.stats == STATS
    assert reasons(out).count("conflicting reports of the same class") == 2
