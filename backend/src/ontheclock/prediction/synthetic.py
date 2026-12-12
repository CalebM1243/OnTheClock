"""A synthetic draft world with known behaviour, for tests and demos.

Real training data has to be crawled from Sleeper on a machine that can reach it. This
generator produces drafts in the corpus format from a simple, *known* process so the
whole pipeline (ADP, fitting, simulation, evaluation) can be exercised anywhere, and so
tests can check that a model recovers behaviour that is really there.

Each simulated manager has a fixed draft style:

* ``balanced``: takes value, fills starting slots, avoids a 3rd QB/TE, K and DEF late;
* ``rb_heavy``: balanced, plus a strong pull toward RBs;
* ``zero_rb``: balanced, but avoids RBs in the first five rounds;
* ``early_qb_te``: balanced, but grabs a QB and a TE in the first four rounds;
* ``autopick``: the best player on the season's fixed platform ranking that fits the
  roster, with no randomness.

Results on synthetic drafts say nothing about how the models do on real drafts; they
only show the machinery works.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick

STYLES = ("balanced", "rb_heavy", "zero_rb", "early_qb_te", "autopick")
STYLE_SHARES = (0.4, 0.15, 0.15, 0.15, 0.15)

_POOL = (
    (Position.QB, 32),
    (Position.RB, 80),
    (Position.WR, 95),
    (Position.TE, 35),
    (Position.K, 20),
    (Position.DEF, 20),
)
_POS_VALUE = {
    Position.QB: 0.8,
    Position.RB: 1.0,
    Position.WR: 1.0,
    Position.TE: 0.75,
    Position.K: 0.2,
    Position.DEF: 0.25,
}
LINEUP: dict[RosterSlot, int] = {
    RosterSlot.QB: 1,
    RosterSlot.RB: 2,
    RosterSlot.WR: 2,
    RosterSlot.TE: 1,
    RosterSlot.FLEX: 1,
    RosterSlot.K: 1,
    RosterSlot.DEF: 1,
    RosterSlot.BENCH: 6,
}
_DEDICATED = {
    Position.QB: 1,
    Position.RB: 2,
    Position.WR: 2,
    Position.TE: 1,
    Position.K: 1,
    Position.DEF: 1,
}


@dataclass(frozen=True)
class SyntheticWorld:
    player_ids: tuple[str, ...]
    positions: tuple[Position, ...]
    managers: tuple[str, ...]
    """Hashed-looking manager ids."""
    styles: tuple[str, ...]
    """Style per manager."""


def make_world(*, managers: int = 300, seed: int = 0) -> SyntheticWorld:
    rng = np.random.default_rng(seed)
    ids: list[str] = []
    positions: list[Position] = []
    for position, count in _POOL:
        for i in range(count):
            ids.append(f"{position.value.lower()}{i:03d}")
            positions.append(position)
    styles = rng.choice(len(STYLES), size=managers, p=STYLE_SHARES)
    return SyntheticWorld(
        player_ids=tuple(ids),
        positions=tuple(positions),
        managers=tuple(hashlib.sha256(f"m{i}".encode()).hexdigest()[:16] for i in range(managers)),
        styles=tuple(STYLES[s] for s in styles),
    )


def _season_values(world: SyntheticWorld, season: int) -> np.ndarray:
    """Market value per player for a season (fixed decay by position + season noise)."""
    rng = np.random.default_rng(10_000 + season)
    values = np.empty(len(world.player_ids))
    index_in_pos: dict[Position, int] = {}
    for i, position in enumerate(world.positions):
        k = index_in_pos.get(position, 0)
        index_in_pos[position] = k + 1
        values[i] = _POS_VALUE[position] * 100 * np.exp(-k / 18) + rng.normal(scale=4)
    return values


def _autopick_choice(
    platform_rank: np.ndarray, positions: list[Position], counts: dict[Position, int], late: bool
) -> int:
    """Index (into the candidates) of the best platform-ranked player that fits: no
    kicker or defense before the last rounds, no second one ever, no third QB or TE."""
    best: int | None = None
    for i, position in enumerate(positions):
        have = counts.get(position, 0)
        if position in (Position.K, Position.DEF):
            if have >= 1 or not late:
                continue
        elif position in (Position.QB, Position.TE) and have >= 2:
            continue
        if best is None or platform_rank[i] < platform_rank[best]:
            best = i
    return best if best is not None else int(np.argmin(platform_rank))


def _utility(
    style: str,
    rank: np.ndarray,
    positions: list[Position],
    counts: dict[Position, int],
    rnd: int,
    rounds: int,
) -> np.ndarray:
    u = -0.35 * rank.astype(float)
    for i, position in enumerate(positions):
        have = counts.get(position, 0)
        need = _DEDICATED[position]
        if position in (Position.K, Position.DEF):
            u[i] += -8.0 if rnd < rounds - 2 or have >= 1 else 2.0
            continue
        if have < need:
            u[i] += 1.0
        if position in (Position.QB, Position.TE) and have >= 2:
            u[i] -= 4.0
        if style == "rb_heavy" and position is Position.RB:
            u[i] += 2.0
        if style == "zero_rb" and position is Position.RB and rnd <= 5:
            u[i] -= 4.0
        if (
            style == "early_qb_te"
            and position in (Position.QB, Position.TE)
            and rnd <= 4
            and have == 0
        ):
            u[i] += 3.0
    return u


def generate_drafts(
    world: SyntheticWorld,
    *,
    drafts: int,
    seasons: tuple[int, ...] = (2024, 2025, 2026),
    teams: int = 12,
    rounds: int = 15,
    seed: int = 1,
    temperature: float = 1.0,
    weeks: tuple[int, ...] | None = None,
    walk_away: float = 0.0,
    come_back: float = 0.0,
    no_account: float = 0.0,
    empty_seats: float = 0.0,
) -> list[CorpusDraft]:
    """``drafts`` complete snake drafts spread evenly over ``seasons``. With ``weeks``
    (ISO week numbers) each season's drafts are spread over those weeks; without, the
    drafts carry no date.

    ``walk_away`` and ``come_back``: after each of his picks a manager who drafts by
    hand leaves with the first chance, and the platform's autopick drafts for him until
    he returns (the second chance, after each pick made for him). ``no_account``: the
    chance a pick the autopick made carries no account (``picked_by_known`` False).
    ``empty_seats``: the chance that a seat drafted by the autopick style is listed
    with no manager (an empty team the platform fills); the picks are the same.
    All zero, the drafts are exactly what they were before these existed."""
    rates = (walk_away, come_back, no_account, empty_seats)
    if not (all(0 <= rate <= 1 for rate in rates) and walk_away < 1):
        raise ValueError("walk_away, come_back, no_account and empty_seats must be probabilities")
    rng = np.random.default_rng(seed)
    # Its own stream, so the drafts without switching don't depend on it.
    absence = np.random.default_rng([seed, 2])
    out: list[CorpusDraft] = []
    values = {s: _season_values(world, s) for s in seasons}
    for d in range(drafts):
        season = seasons[d % len(seasons)]
        market = values[season] + rng.normal(scale=3, size=len(world.player_ids))
        order = np.argsort(-market)  # this room's own ranking
        # The platform's list is the same in every draft of a season; autopick follows it.
        platform_rank = np.argsort(np.argsort(-values[season]))
        members = rng.choice(len(world.managers), size=teams, replace=False)
        counts: list[dict[Position, int]] = [{} for _ in range(teams)]
        away = [False] * teams
        available = np.ones(len(order), dtype=bool)
        picks: list[CorpusPick] = []
        for n in range(1, teams * rounds + 1):
            rnd = (n - 1) // teams + 1
            idx = (n - 1) % teams
            slot = idx if rnd % 2 == 1 else teams - 1 - idx
            style = world.styles[members[slot]]
            cands = order[available[order]][:40]
            positions = [world.positions[c] for c in cands]
            by_autopick = style == "autopick" or away[slot]
            if walk_away > 0 and style != "autopick":
                flip = come_back if away[slot] else walk_away
                away[slot] ^= bool(absence.random() < flip)
            if by_autopick:
                late = rnd >= rounds - 1
                j = cands[_autopick_choice(platform_rank[cands], positions, counts[slot], late)]
            else:
                ranks = np.arange(1, len(cands) + 1)
                u = _utility(style, ranks, positions, counts[slot], rnd, rounds) / temperature
                p = np.exp(u - u.max())
                j = cands[rng.choice(len(cands), p=p / p.sum())]
            available[j] = False
            pos = world.positions[j]
            counts[slot][pos] = counts[slot].get(pos, 0) + 1
            picks.append(
                CorpusPick(
                    pick_no=n,
                    round=rnd,
                    team=slot + 1,
                    player_id=world.player_ids[j],
                    name=world.player_ids[j],
                    position=pos,
                    picked_by_known=not (
                        by_autopick and no_account > 0 and absence.random() < no_account
                    ),
                )
            )
        out.append(
            CorpusDraft(
                platform="synthetic",
                draft_hash=hashlib.sha256(f"draft{seed}-{d}".encode()).hexdigest()[:16],
                league_hash=hashlib.sha256(f"league{d}".encode()).hexdigest()[:16],
                season=str(season),
                start_week=(
                    f"{season}-W{weeks[(d // len(seasons)) % len(weeks)]:02d}" if weeks else None
                ),
                draft_type=DraftType.SNAKE,
                league_kind=LeagueKind.REDRAFT,
                teams=teams,
                rounds=rounds,
                scoring_type="ppr",
                ppr=1.0,
                roster_slots=LINEUP,
                team_managers={
                    i + 1: (
                        None
                        if empty_seats > 0
                        and world.styles[m] == "autopick"
                        and absence.random() < empty_seats
                        else world.managers[m]
                    )
                    for i, m in enumerate(members)
                },
                picks=tuple(picks),
            )
        )
    return out
