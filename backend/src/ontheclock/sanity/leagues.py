"""The league settings the sanity checker drafts in, and the grids of them.

A :class:`League` is a made-up league: a lineup, a bench, a scoring format and
optionally kept players. Its draft is a snake draft with one manager per board column
(``m1`` ...), the way the backtest's replays name them.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field, replace
from typing import Literal

from ontheclock.adapters.sleeper.mapping import build_context
from ontheclock.adapters.sleeper.schemas import SleeperDraft
from ontheclock.domain.enums import DraftStatus, DraftType, LeagueKind, Platform, RosterSlot
from ontheclock.domain.models import (
    DraftContext,
    DraftSettings,
    Keeper,
    Manager,
    RosterRequirements,
    ScoringSettings,
)

Lineup = Literal["1qb", "sf", "2qb"]
Scoring = Literal["ppr", "half", "std"]

PPR: dict[Scoring, float] = {"ppr": 1.0, "half": 0.5, "std": 0.0}
LABEL: dict[Scoring, str] = {"ppr": "ppr", "half": "half_ppr", "std": "std"}
MAX_TEAMS = 16
MAX_BENCH = 30


@dataclass(frozen=True)
class League:
    teams: int = 12
    lineup: Lineup = "1qb"
    scoring: Scoring = "ppr"
    bench: int = 6
    te_premium: float = 0.0
    """Extra points per tight end reception."""
    keepers: int = 0
    """Players each team keeps before the draft."""
    kicker: bool = True
    """Whether the lineup has a kicker slot (some leagues play without one)."""
    flex: int = 1
    season: str = "2025"
    as_mock: bool = False
    """The draft reaches the advice the way a Sleeper mock draft does: no league, and
    the lineup and scoring read from the draft's own settings by the Sleeper adapter.
    A mock lists its starting slots and no bench (a live one was once read as a team
    of ten starters and nothing else, and ended with six quarterbacks)."""

    def __post_init__(self) -> None:
        if not 2 <= self.teams <= MAX_TEAMS:
            raise ValueError(f"teams must be in 2..{MAX_TEAMS}")
        if not 0 <= self.bench <= MAX_BENCH:
            raise ValueError(f"bench must be in 0..{MAX_BENCH}")
        if not 0 <= self.flex <= 3:
            raise ValueError("flex must be in 0..3")
        if not 0 <= self.keepers <= 4:
            raise ValueError("keepers must be in 0..4")
        if not 0 <= self.te_premium <= 2:
            raise ValueError("te_premium must be in 0..2")
        if self.lineup not in ("1qb", "sf", "2qb") or self.scoring not in PPR:
            raise ValueError("unknown lineup or scoring")
        if self.as_mock and (self.keepers or self.te_premium):
            raise ValueError("a mock draft has no keepers and no league scoring")

    @property
    def name(self) -> str:
        parts = [f"{self.teams}t", self.lineup, self.scoring, f"bn{self.bench}"]
        if self.te_premium:
            parts.append(f"tep{self.te_premium:g}")
        if self.keepers:
            parts.append(f"keep{self.keepers}")
        if not self.kicker:
            parts.append("noK")
        if self.flex != 1:
            parts.append(f"flex{self.flex}")
        if self.as_mock:
            parts.append("mock")
        return "-".join(parts)

    @property
    def roster(self) -> RosterRequirements:
        slots = {
            RosterSlot.QB: 2 if self.lineup == "2qb" else 1,
            RosterSlot.RB: 2,
            RosterSlot.WR: 2,
            RosterSlot.TE: 1,
            RosterSlot.FLEX: self.flex,
            RosterSlot.DEF: 1,
            RosterSlot.BENCH: self.bench,
        }
        if self.lineup == "sf":
            slots[RosterSlot.SUPER_FLEX] = 1
        if self.kicker:
            slots[RosterSlot.K] = 1
        return RosterRequirements(slots={slot: n for slot, n in slots.items() if n})

    @property
    def rounds(self) -> int:
        return self.roster.size

    @property
    def scoring_settings(self) -> ScoringSettings:
        # No ``raw`` table: like a mock draft, standard scoring with this many points
        # per reception (see ``league_table``). A partial raw table would pay nothing
        # for every stat it leaves out.
        label = "2qb" if self.lineup != "1qb" else LABEL[self.scoring]
        return ScoringSettings(
            points_per_reception=PPR[self.scoring],
            te_reception_bonus=self.te_premium,
            platform_label=label,
        )

    @property
    def adp_key(self) -> str:
        """The payload's ADP list the room would show: Sleeper's 2QB list for two-QB
        and superflex leagues, else the scoring format's."""
        if self.lineup != "1qb":
            return "adp_2qb"
        return {"ppr": "adp_ppr", "half": "adp_half_ppr", "std": "adp_std"}[self.scoring]

    def mock_draft(self, draft_id: str) -> SleeperDraft:
        """This league as the draft Sleeper serves for a mock: the settings a real one
        carried (starting slots only; no ``slots_bn``, no league)."""
        roster = self.roster
        slots = {
            f"slots_{slot.value.lower()}": n
            for slot, n in roster.slots.items()
            if slot is not RosterSlot.BENCH
        }
        label = "2qb" if self.lineup != "1qb" else LABEL[self.scoring]
        return SleeperDraft.model_validate(
            {
                "draft_id": draft_id,
                "league_id": None,
                "type": "snake",
                "status": "drafting",
                "season": self.season,
                "sport": "nfl",
                "settings": {"teams": self.teams, "rounds": self.rounds, **slots},
                "metadata": {"scoring_type": label, "name": ""},
            }
        )

    def context(self, draft_id: str, keepers: tuple[Keeper, ...] = ()) -> DraftContext:
        teams = self.teams
        roster, scoring = self.roster, self.scoring_settings
        league_id: str | None = f"sanity-{self.name}"
        if self.as_mock:
            read = build_context(self.mock_draft(draft_id))
            roster, scoring, league_id = read.roster, read.scoring, None
        return DraftContext(
            platform=Platform.SLEEPER,
            draft_id=draft_id,
            league_id=league_id,
            season=self.season,
            league_kind=LeagueKind.KEEPER if self.keepers else LeagueKind.REDRAFT,
            status=DraftStatus.DRAFTING,
            settings=DraftSettings(draft_type=DraftType.SNAKE, teams=teams, rounds=self.rounds),
            managers=tuple(
                Manager(platform_id=manager_id(slot), draft_slot=slot)
                for slot in range(1, teams + 1)
            ),
            slot_to_manager_id={slot: manager_id(slot) for slot in range(1, teams + 1)},
            roster=roster,
            scoring=scoring,
            keepers=keepers,
        )


def manager_id(slot: int) -> str:
    return f"m{slot}"


@dataclass(frozen=True)
class Grid:
    name: str
    leagues: tuple[League, ...] = field(default_factory=tuple)


def quick_grid(season: str = "2025") -> Grid:
    """A few leagues that between them vary every setting once (for CI)."""
    leagues = (
        League(12, "1qb", "ppr", bench=7),
        League(10, "1qb", "half", bench=6),
        League(14, "1qb", "std", bench=6),
        League(12, "sf", "ppr", bench=6),
        League(12, "2qb", "half", bench=7),
        League(12, "1qb", "ppr", bench=5, te_premium=0.5),
        League(10, "1qb", "ppr", bench=7, keepers=2),
        League(12, "1qb", "ppr", bench=6, kicker=False),
        League(12, "1qb", "half", bench=10, flex=2),
        # A Sleeper mock as it really arrives (the one that went wrong live).
        League(10, "1qb", "std", bench=5, flex=2, as_mock=True),
    )
    return Grid("quick", tuple(_with_season(league, season) for league in leagues))


def full_grid(season: str = "2025") -> Grid:
    """Every mix of league size, lineup, scoring and bench depth, plus the odd
    settings (TE premium, keepers, no kicker, two flexes, a very deep bench)."""
    lineups: tuple[Lineup, ...] = ("1qb", "sf", "2qb")
    scorings: tuple[Scoring, ...] = ("ppr", "half", "std")
    leagues = [
        League(teams, lineup, scoring, bench=bench)
        for teams, lineup, scoring, bench in itertools.product(
            (10, 12, 14), lineups, scorings, (5, 7, 9)
        )
    ]
    for teams in (10, 12, 14):
        leagues += [
            League(teams, "1qb", "ppr", bench=6, te_premium=0.5),
            League(teams, "sf", "half", bench=6, te_premium=1.0),
            League(teams, "1qb", "ppr", bench=7, keepers=2),
            League(teams, "sf", "ppr", bench=7, keepers=3),
            League(teams, "1qb", "ppr", bench=6, kicker=False),
            League(teams, "1qb", "half", bench=8, flex=2),
            League(teams, "1qb", "ppr", bench=14),
        ]
    return Grid("full", tuple(_with_season(league, season) for league in leagues))


def _with_season(league: League, season: str) -> League:
    return replace(league, season=season)


GRIDS = {"quick": quick_grid, "full": full_grid}
