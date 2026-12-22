"""From an event to an adjusted stat line: the full path, and every bound on it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ontheclock.news import effects as fx
from ontheclock.news.effects import (
    STRUCTURAL,
    Effect,
    EffectError,
    EffectMap,
    adjust,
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


def test_a_season_ending_injury_and_a_retirement_leave_no_games_and_no_stats() -> None:
    for kind, detail in (("injury", "out_for_season"), ("retirement", None)):
        out = adjust(STATS, "4881", [event(kind, detail)], EffectMap())
        assert out.stats["gp"] == 0.0
        assert out.stats["rec_yd"] == 0.0
        assert out.stats["pts_ppr"] == 0.0
        assert out.stats["adp_ppr"] == 30.0  # not a season count
        assert out.stats["rec_pct"] == 0.66
        assert out.changed
        assert out.skipped == ()


def test_structural_effects_cannot_be_overridden_by_a_map() -> None:
    mapped = EffectMap("x", {"injury:out_for_season": Effect(games_share=1.0)})
    out = adjust(STATS, "4881", [event("injury", "out_for_season")], mapped)
    assert out.stats["gp"] == 0.0
    assert set(STRUCTURAL) == {"injury:out_for_season", "retirement"}


def test_a_fitted_injury_share_scales_games_and_every_count() -> None:
    out = adjust(STATS, "4881", [event("injury", "out_long")], FITTED)
    assert out.stats["gp"] == pytest.approx(6.4)
    assert out.stats["rec_tgt"] == pytest.approx(48.0)
    assert out.stats["pts_ppr"] == pytest.approx(88.0)
    assert out.applied[0].games == 0.4
    assert STATS["gp"] == 16.0  # the input is not changed


def test_a_suspension_removes_its_games_and_never_goes_below_zero() -> None:
    out = adjust(STATS, "4881", [event("suspension", games=4)], EffectMap())
    assert out.stats["gp"] == 12.0
    assert out.stats["rec_yd"] == pytest.approx(960.0 * 12 / 16)
    big = adjust(STATS, "4881", [event("suspension", games=17)], EffectMap())
    assert big.stats["gp"] == 0.0
    assert big.stats["pts_ppr"] == 0.0
    both = adjust(
        STATS, "4881", [event("suspension", games=4), event("injury", "out_long")], FITTED
    )
    assert both.stats["gp"] == pytest.approx(16 * 0.4 - 4)
    short = adjust(
        STATS, "4881", [event("suspension", games=8), event("injury", "out_long")], FITTED
    )
    assert short.stats["gp"] == 0.0  # 6.4 - 8, floored


def test_a_fitted_volume_factor_scales_counts_but_not_games() -> None:
    out = adjust(STATS, "4881", [event("role_change", "up")], FITTED)
    assert out.stats["gp"] == 16.0
    assert out.stats["rec_yd"] == pytest.approx(1152.0)
    assert out.stats["pts_ppr"] == pytest.approx(264.0)
    assert out.stats["rec_pct"] == 0.66


def test_a_games_share_and_a_volume_factor_multiply() -> None:
    events = [event("injury", "out_short"), event("role_change", "up")]
    out = adjust(STATS, "4881", events, FITTED)
    assert out.stats["gp"] == pytest.approx(16 * 0.85)
    assert out.stats["rec_yd"] == pytest.approx(960 * 0.85 * 1.2)


def test_the_cap_beside_an_effect_bounds_it() -> None:
    out = adjust(STATS, "4881", [event("role_change", "down")], FITTED)  # volume 0.8, cap 0.1
    assert out.stats["rec_yd"] == pytest.approx(960 * 0.9)
    wide = EffectMap("x", {"role_change:up": Effect(volume=1.5, cap=0.25)})
    assert adjust(STATS, "4881", [event("role_change", "up")], wide).stats[
        "rec_yd"
    ] == pytest.approx(960 * 1.25)


def test_the_total_volume_stays_inside_the_hard_bounds() -> None:
    many = EffectMap(
        "x", {"role_change:up": Effect(volume=1.5), "rookie_role:rotation": Effect(volume=1.5)}
    )
    events = [event("role_change", "up"), event("rookie_role", "rotation")]
    out = adjust(STATS, "4881", events, many)
    assert out.stats["rec_yd"] == pytest.approx(960 * fx.VOLUME_HIGH)
    low = EffectMap(
        "x", {"role_change:down": Effect(volume=0.5), "rookie_role:depth": Effect(volume=0.5)}
    )
    out = adjust(STATS, "4881", [event("role_change", "down"), event("rookie_role", "depth")], low)
    assert out.stats["rec_yd"] == pytest.approx(960 * fx.VOLUME_LOW)


def test_unpriced_classes_move_nothing_and_say_so() -> None:
    out = adjust(STATS, "4881", [event("camp_report", "positive")], FITTED)
    assert out.stats == STATS
    assert not out.changed
    assert out.skipped[0].reason == "unpriced: no effect for this class"
    empty = adjust(STATS, "4881", [event("injury", "out_long")], EffectMap())
    assert empty.stats == STATS
    assert len(empty.skipped) == 1


def test_a_class_wide_effect_prices_every_detail_unless_one_is_named() -> None:
    mapped = EffectMap(
        "x", {"camp_report": Effect(volume=1.05), "camp_report:negative": Effect(volume=0.9)}
    )
    up = adjust(STATS, "4881", [event("camp_report", "positive")], mapped)
    down = adjust(STATS, "4881", [event("camp_report", "negative")], mapped)
    assert up.stats["rec_yd"] == pytest.approx(960 * 1.05)
    assert down.stats["rec_yd"] == pytest.approx(960 * 0.9)


def test_low_confidence_is_reported_and_moves_nothing_by_default() -> None:
    low = event("injury", "out_for_season", confidence="low")
    out = adjust(STATS, "4881", [low], FITTED)
    assert out.stats == STATS
    assert out.skipped[0].reason == "confidence below medium"
    medium = event("injury", "out_for_season", confidence="medium")
    assert adjust(STATS, "4881", [medium], FITTED).stats["gp"] == 0.0
    assert adjust(STATS, "4881", [low], FITTED, minimum=Confidence.LOW).stats["gp"] == 0.0
    assert adjust(STATS, "4881", [medium], FITTED, minimum=Confidence.HIGH).stats == STATS


def test_conflicting_reports_of_one_class_price_nothing() -> None:
    reports = [event("injury", "out_for_season"), event("injury", "back_by_week_1")]
    out = adjust(STATS, "4881", reports, FITTED)
    assert out.stats == STATS
    assert [s.reason for s in out.skipped] == ["conflicting reports of the same class"] * 2
    other = adjust(STATS, "4881", [*reports, event("role_change", "up")], FITTED)
    assert other.stats["rec_yd"] == pytest.approx(1152.0)  # the other class still prices
    games = [event("suspension", games=2), event("suspension", games=6)]
    assert adjust(STATS, "4881", games, FITTED).stats == STATS


def test_the_same_report_twice_counts_once_and_other_players_do_not_count() -> None:
    twice = [event("injury", "out_long"), event("injury", "out_long")]
    assert adjust(STATS, "4881", twice, FITTED).stats["gp"] == pytest.approx(6.4)
    again = [event("injury", "out_long", player_id="4881"), event("injury", "out_long")]
    assert len(adjust(STATS, "4881", again, FITTED).applied) == 1
    elsewhere = event("injury", "out_for_season", player_id="1")
    assert adjust(STATS, "4881", [elsewhere], FITTED).stats == STATS
    assert adjust(STATS, "4881", [], FITTED).stats == STATS


def test_a_player_with_no_games_projected_is_not_divided_by_zero() -> None:
    zero = dict(STATS, gp=0.0)
    out = adjust(zero, "4881", [event("injury", "out_long"), event("role_change", "up")], FITTED)
    assert out.stats["gp"] == 0.0
    assert out.stats["rec_yd"] == pytest.approx(960 * 1.2)
    no_gp = {k: v for k, v in STATS.items() if k != "gp"}
    assert "gp" not in adjust(no_gp, "4881", [event("role_change", "up")], FITTED).stats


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
    out = adjust(STATS, "4881", events, parse_effects(doc(effects={
        "injury:out_long": {"games_share": 0.375}, "role_change:up": {"volume": 1.2},
    })))  # fmt: skip
    assert out.stats["gp"] == pytest.approx(6.0)
    assert out.stats["rec_yd"] == pytest.approx(
        360.0
    )  # the low-confidence role change did not count
    assert [a.key for a in out.applied] == ["injury:out_long"]
    assert [s.reason for s in out.skipped] == ["confidence below medium"]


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
