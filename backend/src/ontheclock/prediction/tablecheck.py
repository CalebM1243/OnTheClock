"""Whether the newest season's average-pick tables can hold a draft.

A table that knows fewer players than a draft takes leaves the simulated room with nobody
to pick at the end: waiting looks free, and even a kicker leads early. In December 2026
one or two late drafts had replaced a season's tables that way, and nothing said so for
five days (docs/ROOM_LIST_ADP.md). So a training run names such tables in its report, and
putting a models folder on the server refuses them (``ontheclock admin models``)."""

from __future__ import annotations

from ontheclock.prediction.dataset import AdpBook

MIN_PLAYERS = 224
"""What a 14-team draft of 16 rounds takes. Every table built from a season's drafts held
248 or more; the December ones 120 to 210."""
MIN_DRAFTS = 50
"""Tables from fewer drafts are a rare format's, thin with nothing wrong."""
MIN_KEPT = 0.75
"""A table with less than this share of the players it had in the folder before."""


def short_tables(book: AdpBook, before: AdpBook | None = None) -> list[str]:
    """One line for each table of ``book``'s newest season that is too short for a
    draft, or much shorter than the same table in ``before``. Empty: nothing to say."""
    seasons = {key: key.split("/", 1)[0] for key in book.tables if "@" not in key}
    if not seasons:
        return []
    newest = max(seasons.values())
    said = []
    for key in sorted(key for key, season in seasons.items() if season == newest):
        table = book.tables[key]
        players = len(table.entries)
        earlier = before.tables.get(key) if before is not None else None
        had = len(earlier.entries) if earlier is not None else 0
        if table.drafts >= MIN_DRAFTS and players < MIN_PLAYERS:
            said.append(f"{key} has {players} players, a draft can take {MIN_PLAYERS}")
        elif players < MIN_KEPT * had:
            said.append(f"{key} has {players} players, it had {had}")
    return said
