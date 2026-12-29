"""Enumerations shared by every platform adapter."""

from __future__ import annotations

from enum import StrEnum


class Platform(StrEnum):
    SLEEPER = "sleeper"
    ESPN = "espn"
    YAHOO = "yahoo"


class DraftType(StrEnum):
    SNAKE = "snake"
    """Slot order flips every round (optionally with a reversal round, e.g. 3RR)."""
    LINEAR = "linear"
    """Same slot order every round."""
    AUCTION = "auction"
    """No pick order: managers nominate and bid with a budget."""


class PlayerPool(StrEnum):
    """Which players a draft room offers."""

    ALL = "all"
    ROOKIES = "rookies"
    """Only players in their rookie season: a dynasty league's yearly rookie draft."""
    VETERANS = "veterans"
    """No rookies: a dynasty startup whose rookies go in a separate draft after it."""


class DynastyDraftKind(StrEnum):
    STARTUP = "startup"
    """A dynasty league's first draft: every player (or every veteran) on the board."""
    ROOKIE = "rookie"
    """A dynasty league's yearly draft of that season's rookies."""


class DraftStatus(StrEnum):
    PRE_DRAFT = "pre_draft"
    DRAFTING = "drafting"
    PAUSED = "paused"
    COMPLETE = "complete"


class Presence(StrEnum):
    """What the user says about who is making a team's picks, over the model's own
    reading of them."""

    AUTO = "auto"
    """Nothing said: the model judges from the team's picks."""
    AUTOPICK = "autopick"
    """The platform is picking for this team (an empty seat, a manager who left)."""
    PRESENT = "present"
    """The manager is at the keyboard, however list-like his picks look."""


class LeagueKind(StrEnum):
    REDRAFT = "redraft"
    KEEPER = "keeper"
    DYNASTY = "dynasty"
    """Read and mapped, but not a supported product target in v1."""
    GUILLOTINE = "guillotine"
    """Sleeper's "Chopped" format (league type 3): the lowest score each week is out."""
    MOCK = "mock"
    """A draft with no league behind it (e.g. a Sleeper mock draft)."""


class Position(StrEnum):
    """A player's fantasy position. IDP positions are grouped the way Sleeper groups them."""

    QB = "QB"
    RB = "RB"
    WR = "WR"
    TE = "TE"
    K = "K"
    DEF = "DEF"
    DL = "DL"
    LB = "LB"
    DB = "DB"


_O = Position  # brevity for the table below


class RosterSlot(StrEnum):
    """A starting-lineup or bench slot, and which positions may fill it."""

    QB = "QB"
    RB = "RB"
    WR = "WR"
    TE = "TE"
    K = "K"
    DEF = "DEF"
    FLEX = "FLEX"
    """RB / WR / TE."""
    WRRB_FLEX = "WRRB_FLEX"
    REC_FLEX = "REC_FLEX"
    """WR / TE."""
    SUPER_FLEX = "SUPER_FLEX"
    """QB / RB / WR / TE."""
    DL = "DL"
    LB = "LB"
    DB = "DB"
    IDP_FLEX = "IDP_FLEX"
    BENCH = "BN"

    @property
    def eligible(self) -> frozenset[Position]:
        return _ELIGIBLE[self]

    @property
    def is_starter(self) -> bool:
        return self is not RosterSlot.BENCH


_ELIGIBLE: dict[RosterSlot, frozenset[Position]] = {
    RosterSlot.QB: frozenset({_O.QB}),
    RosterSlot.RB: frozenset({_O.RB}),
    RosterSlot.WR: frozenset({_O.WR}),
    RosterSlot.TE: frozenset({_O.TE}),
    RosterSlot.K: frozenset({_O.K}),
    RosterSlot.DEF: frozenset({_O.DEF}),
    RosterSlot.FLEX: frozenset({_O.RB, _O.WR, _O.TE}),
    RosterSlot.WRRB_FLEX: frozenset({_O.RB, _O.WR}),
    RosterSlot.REC_FLEX: frozenset({_O.WR, _O.TE}),
    RosterSlot.SUPER_FLEX: frozenset({_O.QB, _O.RB, _O.WR, _O.TE}),
    RosterSlot.DL: frozenset({_O.DL}),
    RosterSlot.LB: frozenset({_O.LB}),
    RosterSlot.DB: frozenset({_O.DB}),
    RosterSlot.IDP_FLEX: frozenset({_O.DL, _O.LB, _O.DB}),
    RosterSlot.BENCH: frozenset(Position),
}
