"""Platform-independent draft domain: the shared pick format and draft context.

Everything downstream of the adapters (pick prediction, research, recommendations,
the overlay) depends only on this package, never on a specific platform.
"""

from ontheclock.domain.enums import (
    DraftStatus,
    DraftType,
    LeagueKind,
    Platform,
    Position,
    Presence,
    RosterSlot,
)
from ontheclock.domain.models import (
    DraftContext,
    DraftPick,
    DraftSettings,
    Keeper,
    Manager,
    PickPosition,
    PlayerRef,
    RosterRequirements,
    ScoringSettings,
    SeasonSettings,
    TradedPick,
)

__all__ = [
    "DraftContext",
    "DraftPick",
    "DraftSettings",
    "DraftStatus",
    "DraftType",
    "Keeper",
    "LeagueKind",
    "Manager",
    "PickPosition",
    "Platform",
    "PlayerRef",
    "Position",
    "Presence",
    "RosterRequirements",
    "RosterSlot",
    "ScoringSettings",
    "SeasonSettings",
    "TradedPick",
]
