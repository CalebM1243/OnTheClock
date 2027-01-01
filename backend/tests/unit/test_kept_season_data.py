"""The kept card holds each week's rosters and points packed, and gives back the same."""

from datetime import UTC, datetime

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.transactions.grade import SeasonData
from ontheclock.transactions.report import Card
from ontheclock.transactions.store import CardStore


def season() -> SeasonData:
    ids = [str(n) for n in range(4000, 4160)]
    teams = {t: frozenset(ids[t * 16 : t * 16 + 16]) for t in range(10)}
    return SeasonData(
        (RosterSlot.QB, RosterSlot.RB),
        dict.fromkeys(ids, Position.RB),
        {w: teams for w in range(1, 18)},
        {w: {p: 7.5 for p in ids} for w in range(1, 18)},
        {w: {Position.RB: 4.0} for w in range(1, 18)},
        {w: teams for w in range(1, 18)},
    )


def test_the_season_comes_back_as_it_was_and_is_held_small() -> None:
    store, data = CardStore(), season()
    card = Card.__new__(Card)
    store.put("me", "1", 2026, card, datetime.now(UTC), season_data=data)
    kept = store.get("me", "1")
    assert kept is not None
    assert kept.season_data == data
    assert kept.packed_data is not None
    assert len(kept.packed_data) < 20_000


def test_a_card_without_a_season() -> None:
    store = CardStore()
    store.put("me", "1", 2026, Card.__new__(Card), datetime.now(UTC))
    kept = store.get("me", "1")
    assert kept is not None
    assert kept.season_data is None
