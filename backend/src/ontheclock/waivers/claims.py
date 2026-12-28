"""What became of a person's own waiver claims in the last run (issue #1715). Pure: no I/O.

What Sleeper sends, read from 60 real leagues of 2025: every claim of one run carries the
same ``status_updated``, a failed one says why in ``metadata.notes``, and a claim lost to
another team is always beside that team's own completed claim. The other reasons (no room on
the roster after an earlier claim was won, no budget left, the player to drop had already
played) have no winner to name, so those claims are left out.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ontheclock.inseason.seasons import finite_numbers

NEWS_FOR = timedelta(hours=36)
"""How long after the run its result is worth saying."""
TAKEN = "claimed by another owner"
"""In Sleeper's own words on a claim that another team won."""
STATUSES = ("complete", "failed")


@dataclass(frozen=True)
class ClaimResult:
    """One claim that was won, or lost to another team."""

    player_id: str
    won: bool
    bid: int | None = None
    dropped: str | None = None
    """Who made room for him."""
    winner: int | None = None
    """Lost: the roster number of the team that got him."""
    winner_bid: int | None = None


@dataclass(frozen=True)
class RunResults:
    ran_at: datetime
    claims: tuple[ClaimResult, ...]
    """Won first, each in the person's own order."""

    def until(self, kickoffs: Iterable[datetime]) -> datetime:
        """When it is no longer news: at the first kickoff after the run, at the latest
        :data:`NEWS_FOR` after it."""
        games = (k for k in kickoffs if k > self.ran_at)
        return min((*games, self.ran_at + NEWS_FOR))


@dataclass(frozen=True)
class Claim:
    """One finished claim as Sleeper sends it."""

    at: int
    roster: int
    player: str
    complete: bool
    note: str
    bid: int | None
    order: float
    dropped: str | None


def last_results(
    moves: Sequence[object], roster: int, players: Collection[str], now: datetime
) -> RunResults | None:
    """The claims of team ``roster`` in the last run it had any in, from the league's
    transactions as Sleeper sends them; ``None`` when that is longer ago than
    :data:`NEWS_FOR` or there is nothing certain to say. ``players``: who is on the team
    now, so nobody it got since is called lost."""
    claims = [c for c in map(claim_of, moves) if c is not None]
    own = [c for c in claims if c.roster == roster]
    if not own:
        return None
    last = max(c.at for c in own)
    ran_at = datetime.fromtimestamp(last / 1000, UTC)
    if not timedelta(0) <= now - ran_at < NEWS_FOR:
        return None
    winners = {c.player: c for c in claims if c.at == last and c.complete}
    won: list[ClaimResult] = []
    lost: dict[str, ClaimResult] = {}
    for claim in sorted((c for c in own if c.at == last), key=lambda c: c.order):
        if claim.complete:
            won.append(ClaimResult(claim.player, True, claim.bid, claim.dropped))
            continue
        winner = winners.get(claim.player)
        if winner is None or winner.roster == roster or TAKEN not in claim.note:
            continue
        if claim.player in players:
            continue
        # Claimed twice (with another player to drop): one loss, told with the first bid.
        lost.setdefault(
            claim.player,
            ClaimResult(claim.player, False, claim.bid, None, winner.roster, winner.bid),
        )
    found = (*won, *lost.values())
    return RunResults(ran_at, found) if found else None


def claim_of(move: object) -> Claim | None:
    """``move`` as a finished waiver claim; ``None`` for anything else, so a waiting claim is
    never shown."""
    if not isinstance(move, dict) or move.get("type") != "waiver":
        return None
    at, rosters, adds = move.get("status_updated"), move.get("roster_ids"), move.get("adds")
    if type(at) is not int or not 0 < at < 32_503_680_000_000:
        return None
    if not isinstance(rosters, list) or len(rosters) != 1 or type(rosters[0]) is not int:
        return None
    if not isinstance(adds, dict) or len(adds) != 1 or move.get("status") not in STATUSES:
        return None
    numbers = finite_numbers(move.get("settings"))
    metadata, drops = move.get("metadata"), move.get("drops")
    note = metadata.get("notes") if isinstance(metadata, Mapping) else None
    bid = numbers.get("waiver_bid")
    return Claim(
        at=at,
        roster=rosters[0],
        player=str(next(iter(adds))),
        complete=move["status"] == "complete",
        # Without the reason, a claim beside another team's completed one counts as lost.
        note=note if isinstance(note, str) and note else TAKEN,
        bid=None if bid is None else int(bid),
        order=numbers.get("seq", 0.0),
        dropped=str(next(iter(drops))) if isinstance(drops, dict) and drops else None,
    )
