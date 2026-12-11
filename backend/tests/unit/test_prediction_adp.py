from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction.adp import MIN_SD, AdpAccumulator, AdpTable, compute_adp
from tests.prediction_helpers import make_draft


def _players(*ids: str) -> list[tuple[str, Position | None]]:
    return [(pid, Position.RB) for pid in ids]


def _entry(table: AdpTable, player_id: str) -> tuple[float, float, float]:
    entry = next(e for e in table.entries if e.player_id == player_id)
    return entry.adp, entry.sd, entry.drafted_share


def test_adp_is_the_mean_pick_with_a_spread_floor() -> None:
    a = make_draft(_players("x", "y", "z"), teams=12, rounds=1, draft_hash="a")
    b = make_draft(_players("y", "x", "z"), teams=12, rounds=1, draft_hash="b")
    table = compute_adp([a, b], key="2026/ppr")
    assert table.key == "2026/ppr"
    assert table.drafts == 2
    assert _entry(table, "x") == (1.5, MIN_SD, 1.0)
    assert _entry(table, "z") == (3.0, MIN_SD, 1.0)  # no disagreement -> the floor
    assert [e.player_id for e in table.entries] == ["x", "y", "z"]  # ADP order, ties by id


def test_picks_are_scaled_to_twelve_team_units() -> None:
    # Pick 30 of a 10-team draft is pick 36 of a 12-team one.
    players = _players(*[f"p{i}" for i in range(30)])
    table = compute_adp([make_draft(players, teams=10, rounds=3)])
    assert _entry(table, "p29")[0] == pytest.approx(36.0)


def test_undrafted_players_count_at_the_end_of_the_draft() -> None:
    # 12 teams x 2 rounds: an undrafted player counts as pick 25.
    full = [f"p{i}" for i in range(24)]
    with_x = make_draft(_players(*full[:9], "x", *full[10:]), teams=12, rounds=2, draft_hash="a")
    without_x = make_draft(_players(*full), teams=12, rounds=2, draft_hash="b")
    adp, sd, share = _entry(compute_adp([with_x, without_x]), "x")
    assert adp == pytest.approx((10 + 25) / 2)
    assert sd == pytest.approx(7.5)
    assert share == 0.5


def test_rarely_drafted_players_are_left_out() -> None:
    drafts = [
        make_draft(_players("a", "rare" if i == 0 else "b"), teams=2, rounds=1, draft_hash=str(i))
        for i in range(10)
    ]
    assert {e.player_id for e in compute_adp(drafts, min_share=0.2).entries} == {"a", "b"}
    assert "rare" in {e.player_id for e in compute_adp(drafts, min_share=0.05).entries}


def test_keepers_and_repeated_players_do_not_count() -> None:
    draft = make_draft(_players("kept", "a", "a", "b"), teams=2, rounds=2, keepers=frozenset({1}))
    table = compute_adp([draft])
    assert {e.player_id for e in table.entries} == {"a", "b"}
    assert _entry(table, "a")[0] == pytest.approx(2 * 6)  # first time only: pick 2, x 12/2


def test_empty_corpus_gives_an_empty_table() -> None:
    table = AdpAccumulator("k").table()
    assert table.drafts == 0
    assert table.entries == ()


def test_table_round_trips_through_a_file(tmp_path: Path) -> None:
    table = compute_adp([make_draft(_players("a", "b"), teams=2, rounds=1)], key="k")
    path = tmp_path / "nested" / "adp.json"
    table.save(path)
    assert AdpTable.load(path) == table
