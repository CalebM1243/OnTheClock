"""Is a value board believable? Checks against the market before its numbers are used.

Our ranking should mostly agree with where players are drafted, and disagree only
where a finding gives the reason:

* **Agreement.** The rank correlation (Spearman) with the consensus order must reach a
  floor (0.8), or the board fails.
* **Movers.** A player more than two rounds of a 12-team draft (24 spots) from the
  consensus is flagged, with the findings that moved him. A flagged player with no
  finding behind him is called out.
* **Mover cap.** If more than 15% of players are flagged, the board fails: that is a
  broken prompt or weight, not insight.
* **Position mix.** The count of each position in our top 50 should be within 3 of the
  consensus top 50.
* **Unlisted players.** The ranks above are among players on both lists, so a player
  only we rank cannot show up as a mover. One of those in our top 50 is called out by
  name: the market not listing a player we rate that highly is a wrong id or a wrong
  projection far more often than a find.

The thresholds are the design's first guesses, to be tuned on a pilot run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import Position
from ontheclock.valuation.value import PlayerValue


@dataclass(frozen=True)
class CheckSettings:
    min_correlation: float = 0.8
    mover_spots: int = 24
    max_mover_share: float = 0.15
    top: int = 50
    position_tolerance: int = 3
    min_players: int = 10
    """Fewer players in common than this can't be checked, and fails."""

    def __post_init__(self) -> None:
        if not -1 <= self.min_correlation <= 1 or not 0 <= self.max_mover_share <= 1:
            raise ValueError("min_correlation must be in -1..1 and max_mover_share in 0..1")
        if min(self.mover_spots, self.top, self.min_players) < 1 or self.position_tolerance < 0:
            raise ValueError("mover_spots, top and min_players must be >= 1, tolerance >= 0")
        if self.min_players < 3:
            raise ValueError("a rank correlation needs at least 3 players")


@dataclass(frozen=True)
class Mover:
    player_id: str
    name: str
    position: Position | None
    our_rank: int
    consensus_rank: int
    reasons: tuple[str, ...]
    """The summaries of the findings that changed the player's numbers."""

    @property
    def spots(self) -> int:
        """Positive: we like the player more than the market does."""
        return self.consensus_rank - self.our_rank

    @property
    def explained(self) -> bool:
        return bool(self.reasons)


@dataclass(frozen=True)
class ConsensusCheck:
    players: int
    """Players on both lists; the ranks are among these."""
    correlation: float | None
    movers: tuple[Mover, ...]
    position_mix: dict[Position, tuple[int, int]]
    """(ours, consensus) in the top players, for positions where the two differ."""
    failures: tuple[str, ...]
    warnings: tuple[str, ...]
    unlisted: tuple[str, ...] = ()
    """Players in the top of our whole board that the consensus does not list (names,
    or ids where there is no name), best first."""
    only_ours: int = 0
    """Players on our board that the consensus does not list, at any rank."""
    only_theirs: int = 0
    """Players the consensus lists that our board does not value."""

    @property
    def passed(self) -> bool:
        return not self.failures

    @property
    def mover_share(self) -> float:
        return len(self.movers) / self.players if self.players else 0.0


def spearman(first: Sequence[int], second: Sequence[int]) -> float:
    """Rank correlation of two rankings of the same things (each 1..n, no ties)."""
    n = len(first)
    if n != len(second) or n < 3:
        raise ValueError("need two rankings of the same 3 or more things")
    squared = sum((a - b) ** 2 for a, b in zip(first, second, strict=True))
    return 1.0 - 6.0 * squared / (n * (n * n - 1))


def consensus_check(
    board: Sequence[PlayerValue],
    consensus: Sequence[str],
    settings: CheckSettings | None = None,
) -> ConsensusCheck:
    """Compare ``board`` (best value first) with ``consensus`` (player ids, first
    drafted first). Players on only one of the lists are left out of both rankings."""
    settings = settings or CheckSettings()
    if len(set(consensus)) != len(consensus):
        raise ValueError("the consensus list names a player twice")
    listed = set(consensus)
    if len({player.player_id for player in board}) != len(board):
        raise ValueError("the board lists a player twice")
    ours = [player for player in board if player.player_id in listed]
    valued = {player.player_id for player in ours}
    theirs = [player_id for player_id in consensus if player_id in valued]
    n = len(ours)
    # Players only one side lists are left out of the ranks, but not out of sight.
    only_ours = len(board) - n
    only_theirs = len(consensus) - n
    unlisted = tuple(
        player.name or player.player_id
        for player in board[: settings.top]
        if player.player_id not in listed
    )
    unlisted_warning = (
        (
            f"{len(unlisted)} of our top {min(settings.top, len(board))} are not on the "
            "consensus list: " + ", ".join(unlisted[:10]),
        )
        if unlisted
        else ()
    )
    if n < settings.min_players:
        return ConsensusCheck(
            players=n,
            correlation=None,
            movers=(),
            position_mix={},
            failures=(f"only {n} players are on both lists; {settings.min_players} are needed",),
            warnings=unlisted_warning,
            unlisted=unlisted,
            only_ours=only_ours,
            only_theirs=only_theirs,
        )
    consensus_rank = {player_id: rank for rank, player_id in enumerate(theirs, start=1)}
    our_ranks = list(range(1, n + 1))
    their_ranks = [consensus_rank[player.player_id] for player in ours]
    correlation = spearman(our_ranks, their_ranks)
    movers = tuple(
        Mover(
            player_id=player.player_id,
            name=player.name,
            position=player.position,
            our_rank=rank,
            consensus_rank=consensus_rank[player.player_id],
            reasons=tuple(r.summary or r.criterion for r in player.reasons),
        )
        for rank, player in enumerate(ours, start=1)
        if abs(consensus_rank[player.player_id] - rank) > settings.mover_spots
    )
    failures: list[str] = []
    warnings: list[str] = list(unlisted_warning)
    if correlation < settings.min_correlation:
        failures.append(
            f"rank correlation with the consensus is {correlation:.2f}, "
            f"below {settings.min_correlation:.2f}"
        )
    share = len(movers) / n
    if share > settings.max_mover_share:
        failures.append(
            f"{len(movers)} of {n} players ({share:.0%}) are more than {settings.mover_spots} "
            f"spots from the consensus; at most {settings.max_mover_share:.0%} may be"
        )
    unexplained = [mover.name or mover.player_id for mover in movers if not mover.explained]
    if unexplained:
        warnings.append(
            f"{len(unexplained)} far from the consensus with no finding behind it: "
            + ", ".join(unexplained[:10])
        )
    position_of = {player.player_id: player.position for player in ours}
    top = min(settings.top, n)
    our_mix = Counter(player.position for player in ours[:top])
    their_mix = Counter(position_of[player_id] for player_id in theirs[:top])
    mix: dict[Position, tuple[int, int]] = {}
    for position in Position:
        pair = (our_mix[position], their_mix[position])
        if pair[0] != pair[1]:
            mix[position] = pair
        if abs(pair[0] - pair[1]) > settings.position_tolerance:
            warnings.append(
                f"{pair[0]} {position.value} in our top {top}, {pair[1]} in the consensus top {top}"
            )
    return ConsensusCheck(
        players=n,
        correlation=correlation,
        movers=movers,
        position_mix=mix,
        failures=tuple(failures),
        warnings=tuple(warnings),
        unlisted=unlisted,
        only_ours=only_ours,
        only_theirs=only_theirs,
    )
