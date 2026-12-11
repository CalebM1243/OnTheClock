from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock.domain.enums import Position
from ontheclock.prediction.adp import MIN_SD, AdpAccumulator, AdpTable, compute_adp
from ontheclock.prediction.corpus import CorpusDraft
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
    assert {e.player_id for e in table.entries} == {"a", "b"}  # only ever kept: no ADP
    assert _entry(table, "a")[0] == pytest.approx(2 * 6)  # first time only: pick 2, x 12/2


def test_a_draft_where_the_player_was_kept_says_nothing_about_their_adp() -> None:
    """Taken at pick 5 or 6 in 18 drafts and kept in 2 more: the ADP is 5.5 with full
    confidence, not dragged to the end of the draft by the two keeper leagues."""
    names = [f"p{i}" for i in range(24)]

    def draft(i: int, star_at: int, keeper: bool) -> CorpusDraft:
        order = [n for n in names if n != "p0"]
        order.insert(star_at - 1, "p0")
        keepers = frozenset({star_at}) if keeper else frozenset()
        return make_draft(_players(*order), teams=12, rounds=2, draft_hash=str(i), keepers=keepers)

    drafted = [draft(i, 5 + i % 2, keeper=False) for i in range(18)]
    kept = [draft(100 + i, 20, keeper=True) for i in range(2)]
    adp, sd, share = _entry(compute_adp([*drafted, *kept]), "p0")
    assert adp == pytest.approx(5.5)
    assert sd == MIN_SD  # the real spread is 0.5; the floor applies
    assert share == 1.0
    # Everyone else is still averaged over all 20 drafts.
    assert compute_adp([*drafted, *kept]).drafts == 20
    assert _entry(compute_adp([*drafted, *kept]), "p1")[2] == 1.0


def test_a_keeper_listing_wins_over_a_pick_of_the_same_player() -> None:
    draft = make_draft(_players("a", "x", "b", "x"), teams=2, rounds=2, keepers=frozenset({4}))
    plain = make_draft(_players("a", "b", "c", "x"), teams=2, rounds=2, draft_hash="plain")
    adp, _, share = _entry(compute_adp([draft, plain]), "x")
    assert adp == pytest.approx(4 * 6)  # only the plain draft counts for x
    assert share == 1.0


def test_undrafted_counts_at_each_drafts_own_end() -> None:
    """A 2-round and a 4-round draft: a player missing from the short one counts as
    pick 25 there, one missing from the long one as pick 49, not at the average end."""
    names = [f"p{i}" for i in range(48)]
    short = make_draft(_players(*names[:23], "only-short"), teams=12, rounds=2, draft_hash="short")
    long = make_draft(_players(*names[:47], "only-long"), teams=12, rounds=4, draft_hash="long")
    table = compute_adp([short, long])
    assert _entry(table, "only-short")[0] == pytest.approx((24 + 49) / 2)
    assert _entry(table, "only-long")[0] == pytest.approx((48 + 25) / 2)
    assert _entry(table, "only-long")[1] == pytest.approx((48 - 25) / 2)
    assert _entry(table, "p0")[0] == 1.0


def test_empty_corpus_gives_an_empty_table() -> None:
    table = AdpAccumulator("k").table()
    assert table.drafts == 0
    assert table.entries == ()


def test_table_round_trips_through_a_file(tmp_path: Path) -> None:
    table = compute_adp([make_draft(_players("a", "b"), teams=2, rounds=1)], key="k")
    path = tmp_path / "nested" / "adp.json"
    table.save(path)
    assert AdpTable.load(path) == table


def test_absorbing_another_accumulator_is_the_same_as_seeing_its_drafts() -> None:
    players = _players(*"abcdefgh")
    first = [make_draft(players, draft_hash=f"a{i}") for i in range(2)]
    second = [make_draft(players[::-1], teams=2, rounds=3, draft_hash="b", keepers=frozenset({2}))]
    a, b, everything = AdpAccumulator("k"), AdpAccumulator(), AdpAccumulator("k")
    for draft in first:
        a.add(draft)
    for draft in second:
        b.add(draft)
    for draft in [*first, *second]:
        everything.add(draft)
    before = b.table()
    a.absorb(b)
    assert a.drafts == 3
    assert a.table() == everything.table()
    assert b.table() == before  # the absorbed one is unchanged
