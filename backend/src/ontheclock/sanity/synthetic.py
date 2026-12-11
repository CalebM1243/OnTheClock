"""A made-up season projections payload shaped like Sleeper's, for CI.

Real payloads are never committed, so CI drafts on this one. Its curves are
Sleeper's 2025 season projections (``pts_std`` at given position ranks, and
receptions per point), and its ADP lists put kickers and defenses where real drafts do (the first
around pick 95, the rest through the last rounds). Deterministic for a seed.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow

# Position: (players, receptions per point, (rank, pts_std) knots). The knots are
# Sleeper's 2025 season projections at those position ranks (0 = the best); points
# between knots are interpolated. The cliffs matter: past the 32 starting QBs the
# next ones project like backups, and kickers fall off after 32.
SHAPE: dict[str, tuple[int, float, tuple[tuple[int, float], ...]]] = {
    "QB": (
        60,
        0.0,
        (
            (0, 359),
            (2, 354),
            (5, 327),
            (8, 312),
            (11, 291),
            (15, 286),
            (19, 268),
            (23, 253),
            (27, 211),
            (31, 173),
            (35, 107),
            (41, 28),
            (47, 17),
            (59, 13),
        ),
    ),
    "RB": (
        110,
        0.2,
        (
            (0, 264),
            (2, 252),
            (5, 224),
            (8, 208),
            (11, 199),
            (15, 178),
            (19, 161),
            (23, 152),
            (27, 140),
            (31, 122),
            (35, 108),
            (41, 100),
            (47, 82),
            (59, 63),
            (74, 42),
            (89, 25),
            (109, 5),
        ),
    ),
    "WR": (
        140,
        0.56,
        (
            (0, 215),
            (2, 194),
            (5, 179),
            (8, 171),
            (11, 158),
            (15, 154),
            (19, 151),
            (23, 141),
            (27, 136),
            (31, 130),
            (35, 124),
            (41, 114),
            (47, 102),
            (59, 85),
            (74, 67),
            (89, 56),
            (109, 40),
            (139, 18),
        ),
    ),
    "TE": (
        70,
        0.68,
        (
            (0, 150),
            (2, 137),
            (5, 102),
            (8, 92),
            (11, 87),
            (15, 83),
            (19, 73),
            (23, 70),
            (27, 67),
            (31, 56),
            (35, 43),
            (41, 36),
            (47, 26),
            (59, 18),
            (69, 10),
        ),
    ),
    "K": (
        40,
        0.0,
        (
            (0, 118),
            (2, 103),
            (5, 99),
            (8, 98),
            (11, 95),
            (15, 93),
            (19, 89),
            (23, 82),
            (27, 79),
            (31, 64),
            (35, 25),
            (39, 18),
        ),
    ),
    "DEF": (
        32,
        0.0,
        (
            (0, 101),
            (2, 98),
            (5, 97),
            (8, 94),
            (11, 88),
            (15, 86),
            (19, 82),
            (23, 81),
            (27, 77),
            (31, 71),
        ),
    ),
}
# Starters the market prices each position against, per 12 teams (1-QB, 2-QB).
_MARKET_RANK = {"QB": (14, 26), "RB": (30, 30), "WR": (38, 38), "TE": (13, 13)}
_ADP_KEYS = {"adp_ppr": 1.0, "adp_half_ppr": 0.5, "adp_std": 0.0, "adp_2qb": 1.0}
FIRST_KICK = 95.0
"""Where the first kicker or defense goes in a 12-team draft (Sleeper 2025: 97-100)."""


def synthetic_payload(seed: int = 7, season: str = "2025") -> list[dict[str, Any]]:
    """The raw JSON rows of a season projections payload."""
    rng = np.random.default_rng(seed)
    players: list[dict[str, Any]] = []
    for position, (count, per_point, knots) in SHAPE.items():
        ranks = [rank for rank, _ in knots]
        values = [value for _, value in knots]
        for n in range(count):
            # A little noise so the curve isn't perfectly smooth (ties break by id).
            curve = float(np.interp(n, ranks, values))
            points = round(max(1.0, curve * float(rng.uniform(0.97, 1.03))), 1)
            stats: dict[str, float] = {"pts_std": points}
            if per_point:
                stats["rec"] = round(points * per_point, 1)
            players.append(
                {
                    "player_id": f"{position.lower()}{n + 1}",
                    "position": position,
                    "rank": n,
                    "stats": stats,
                }
            )
    for key, ppr in _ADP_KEYS.items():
        _set_adp(players, key, ppr, two_qb=key == "adp_2qb", rng=rng)
    return [
        {
            "player_id": one["player_id"],
            "stats": one["stats"],
            "player": {
                "first_name": one["position"],
                "last_name": str(one["rank"] + 1),
                "position": one["position"],
                "team": "KC",
            },
            "category": "proj",
            "season": season,
            "company": "synthetic",
        }
        for one in players
    ]


def _set_adp(
    players: list[dict[str, Any]],
    key: str,
    ppr: float,
    *,
    two_qb: bool,
    rng: np.random.Generator,
) -> None:
    """The market's order: points over the market's own replacement at the position,
    with some noise; kickers and defenses from :data:`FIRST_KICK` on."""

    def worth(one: dict[str, Any]) -> float:
        return float(one["stats"]["pts_std"] + ppr * one["stats"].get("rec", 0.0))

    base: dict[str, float] = {}
    for position, ranks in _MARKET_RANK.items():
        group = sorted((worth(p) for p in players if p["position"] == position), reverse=True)
        base[position] = group[min(ranks[int(two_qb)], len(group) - 1)]
    skill = [p for p in players if p["position"] in base]
    noisy = {id(p): worth(p) - base[p["position"]] + float(rng.normal(0.0, 8.0)) for p in skill}
    skill.sort(key=lambda p: -noisy[id(p)])
    spare = sorted(
        (p for p in players if p["position"] not in base),
        key=lambda p: p["rank"] + float(rng.normal(0.0, 1.5)),
    )
    # Kickers and defenses take every third pick from FIRST_KICK on.
    order: list[dict[str, Any]] = []
    s = k = 0
    while s < len(skill) or k < len(spare):
        pick = len(order) + 1
        if k < len(spare) and (s >= len(skill) or (pick >= FIRST_KICK and pick % 3 == 0)):
            order.append(spare[k])
            k += 1
        else:
            order.append(skill[s])
            s += 1
    for adp, one in enumerate(order, start=1):
        one["stats"][key] = float(adp)


def synthetic_rows(seed: int = 7, season: str = "2025") -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(synthetic_payload(seed, season))
