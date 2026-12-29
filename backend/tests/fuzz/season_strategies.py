"""Hypothesis strategies for a season: a league as Sleeper would send it, its players and
the week it is in (issue #2177).

Only what Sleeper could send is drawn: 2 to 32 teams, the spots the lineup code knows,
empty teams, empty starting spots, players nobody knows, settings left out, any week of
the season, before or during the games.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hypothesis import strategies as st

from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.lineups.league import EMPTY
from ontheclock.waivers.live import LivePlayer
from tests.fuzz.strategies import EXPLORE

POSITIONS = (Position.QB, Position.RB, Position.WR, Position.TE, Position.K, Position.DEF)
SPOTS = ("QB", "RB", "WR", "TE", "FLEX", "SUPER_FLEX", "REC_FLEX", "WRRB_FLEX", "K", "DEF")
ME = "u1"
TIME_LIMIT = 900 if EXPLORE else 60
"""Seconds a property may take in all, so that a hang fails."""
CASE_MS = 10_000
"""Milliseconds one league may take."""

points = st.one_of(
    st.just(0.0),
    st.floats(0.1, 40.0, allow_nan=False),
    st.floats(-10.0, 0.0, allow_nan=False),
    st.sampled_from([0.01, 300.0, 5000.0]),
)


@dataclass(frozen=True)
class DrawnLeague:
    league: dict[str, Any]
    rosters: list[dict[str, Any]]
    users: list[dict[str, Any]]
    matchups: list[dict[str, Any]]
    players: dict[str, LivePlayer]
    week: int
    mine: int
    started: frozenset[str]
    """Players whose game has kicked off."""
    share: dict[str, float]
    scores: dict[str, float]

    @property
    def rostered(self) -> frozenset[str]:
        return frozenset(p for r in self.rosters for p in r["players"])


@st.composite
def live_players(draw: st.DrawFn, player_id: str) -> LivePlayer:
    injury = draw(st.sampled_from([None, None, None, "Questionable", "Doubtful", "Out", "IR"]))
    return LivePlayer(
        player_id=player_id,
        name=f"Player {player_id}",
        position=draw(st.sampled_from(POSITIONS)),
        team=draw(st.sampled_from(["KC", "BUF", None])),
        injury=injury,
        this_week=draw(points),
        per_game=draw(points),
        plays_next_week=draw(st.sampled_from([None, True, False])),
        bye_week=draw(st.one_of(st.none(), st.integers(5, 14))),
    )


@st.composite
def _starters(
    draw: st.DrawFn, spots: list[str], players: list[str], known: dict[str, LivePlayer]
) -> list[str]:
    """Who is set in each spot: somebody who may sit there, or nobody."""
    free = list(players)
    out = []
    for spot in spots:
        fits = [p for p in free if known[p].position in RosterSlot(spot).eligible]
        picked = draw(st.sampled_from([*fits, *fits, EMPTY]))
        if picked != EMPTY:
            free.remove(picked)
        out.append(picked)
    return out


@st.composite
def leagues(draw: st.DrawFn, max_teams: int = 32) -> DrawnLeague:
    teams = draw(st.one_of(st.integers(2, 8), st.integers(2, max_teams)))
    spots = draw(st.lists(st.sampled_from(SPOTS), min_size=1, max_size=10))
    bench = draw(st.integers(0, 6))
    week = draw(st.integers(1, 18))
    rosters: list[dict[str, Any]] = []
    matchups: list[dict[str, Any]] = []
    owned: list[str] = []
    order = draw(st.permutations(range(1, teams + 1)))
    pair_of = {team: i // 2 + 1 for i, team in enumerate(order)}
    paired = draw(st.sampled_from([True, True, True, False]))
    size = st.integers(0, min(len(spots) + bench, 12))
    known: dict[str, LivePlayer] = {}
    for number in range(1, teams + 1):
        players = [f"{number}-{i}" for i in range(draw(size))]
        owned += players
        known.update({p: draw(live_players(p)) for p in players})
        starters = draw(_starters(spots, players, known))
        settings = draw(
            st.fixed_dictionaries(
                {},
                optional={
                    "wins": st.integers(0, 17),
                    "losses": st.integers(0, 17),
                    "ties": st.integers(0, 3),
                    "fpts": st.integers(0, 3000),
                    "waiver_budget_used": st.integers(0, 100),
                },
            )
        )
        rosters.append(
            {
                "roster_id": number,
                "owner_id": ME if number == 1 else f"u{number}",
                "players": players,
                "starters": starters,
                "reserve": draw(st.sampled_from([None, players[:1]])),
                "settings": settings,
            }
        )
        matchups.append(
            {
                "roster_id": number,
                "matchup_id": pair_of[number] if paired and draw(st.integers(0, 9)) else None,
                "starters": starters,
                "players": players,
            }
        )
    wire = [f"free-{i}" for i in range(draw(st.integers(0, 12)))]
    # Some rostered players are ones nobody knows: no row in this week's numbers.
    unknown = set(draw(st.lists(st.sampled_from(owned or [""]), max_size=4)))
    known.update({p: draw(live_players(p)) for p in wire})
    numbers = {p: player for p, player in known.items() if p not in unknown}
    playing = draw(st.booleans())
    started = frozenset(draw(st.lists(st.sampled_from(owned or [""]), max_size=8))) - {""}
    started = started if playing else frozenset()
    share = {p: draw(st.floats(0.0, 1.0)) for p in sorted(started)}
    scores = {p: draw(points) for p in sorted(started)}
    settings = draw(
        st.fixed_dictionaries(
            {},
            optional={
                "playoff_week_start": st.sampled_from([0, 1, 13, 14, 15, 18]),
                "playoff_teams": st.integers(0, 16),
                "playoff_round_type": st.integers(0, 2),
                "best_ball": st.sampled_from([0, 0, 0, 1]),
                "type": st.integers(0, 2),
                "league_average_match": st.integers(0, 1),
            },
        )
    )
    league = {
        "roster_positions": [*spots, *["BN"] * bench],
        "settings": settings,
        "season": "2026",
    }
    users = [{"user_id": r["owner_id"], "display_name": "Someone"} for r in rosters]
    return DrawnLeague(league, rosters, users, matchups, numbers, week, 1, started, share, scores)
