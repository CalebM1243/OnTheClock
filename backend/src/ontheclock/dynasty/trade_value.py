"""The dynasty trade value chart and trade check (docs/DYNASTY_TRADES.md).

Values are points above a starter's replacement level over the next three seasons
(:mod:`ontheclock.dynasty.trade_fit` measured the curves on real dynasty drafts and
saved them in ``trade_chart.json``). Today's players are placed by the platform's
current dynasty draft list (Sleeper's ``adp_dynasty_ppr`` / ``adp_dynasty_2qb``, which
comes with the season projections the server already reads), so the chart moves with
the market; the curve turns a place into points.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ontheclock.adapters.sleeper.projections import SleeperStatRow, listed_players

CHART_FILE = Path(__file__).with_name("trade_chart.json")
TEAMS = 12
"""The league size the curves were measured in."""
ROUNDS = 4
CHART_POSITIONS = ("QB", "RB", "WR", "TE")
MAX_SIDE_ITEMS = 12
"""Most players plus picks one side of a checked trade may hold."""


class TradeFormat(StrEnum):
    ONE_QB = "1qb"
    SUPERFLEX = "sf"


LIST_FIELD: Mapping[TradeFormat, str] = {
    TradeFormat.ONE_QB: "adp_dynasty_ppr",
    TradeFormat.SUPERFLEX: "adp_dynasty_2qb",
}
BUCKET: Mapping[TradeFormat, str] = {TradeFormat.ONE_QB: "ppr", TradeFormat.SUPERFLEX: "ppr-sf"}


class PlayerCurve(BaseModel):
    """``scale x exp(-place / decay)``: value of the ``place``-th QB/RB/WR/TE."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    scale: float = Field(ge=0)
    decay: float = Field(gt=0)

    def at(self, place: float) -> float:
        return self.scale * math.exp(-max(place, 1.0) / self.decay)


class PickCurve(BaseModel):
    """A sum of two decays: value of the ``place``-th rookie taken (1.01 = 1)."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    fast_scale: float = Field(ge=0)
    fast_decay: float = Field(gt=0)
    slow_scale: float = Field(ge=0)
    slow_decay: float = Field(gt=0)

    def at(self, place: float) -> float:
        p = max(place, 1.0)
        return self.fast_scale * math.exp(-p / self.fast_decay) + self.slow_scale * math.exp(
            -p / self.slow_decay
        )


class MarginRow(BaseModel):
    """On held-out seasons: made-up trades whose favored side led by at least
    ``lead`` (share of its value), and how often that side really scored more."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    lead: float
    trades: int
    right: float


class FormatCurves(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    players: PlayerCurve
    picks: PickCurve
    margins: tuple[MarginRow, ...]


class ChartFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    horizon: int
    fitted_on: str
    """Which drafts and seasons the curves came from."""
    formats: dict[TradeFormat, FormatCurves]


@cache
def load_chart_file(path: Path = CHART_FILE) -> ChartFile:
    return ChartFile.model_validate(json.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True, slots=True)
class ChartPlayer:
    player_id: str
    name: str
    position: str
    team: str | None
    place: int
    """1 = the first QB/RB/WR/TE on the list."""
    value: float


@dataclass(frozen=True)
class Chart:
    format: TradeFormat
    players: tuple[ChartPlayer, ...]
    curves: FormatCurves
    _by_id: Mapping[str, ChartPlayer] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_by_id", {p.player_id: p for p in self.players})

    def player(self, player_id: str) -> ChartPlayer | None:
        return self._by_id.get(player_id)

    def pick_value(self, round_: int, slot: int | None, teams: int = TEAMS) -> float:
        """A rookie pick, ``slot`` 1..teams within the round, or the round's average
        when the slot isn't known yet. Places are counted as in a 12-team draft (the
        curves were measured there): the 1.06 of a 10-team league is the 6th rookie
        taken either way, its 2.01 the 11th."""
        if not 1 <= round_ <= ROUNDS:
            raise ValueError(f"round must be 1 to {ROUNDS}")
        if not 2 <= teams <= 32:
            raise ValueError("teams must be 2 to 32")
        if slot is not None and not 1 <= slot <= teams:
            raise ValueError(f"slot must be 1 to {teams}")
        slots = [slot] if slot is not None else list(range(1, teams + 1))
        curve = self.curves.picks
        return sum(curve.at((round_ - 1) * teams + s) for s in slots) / len(slots)


def build_chart(rows: Iterable[SleeperStatRow], fmt: TradeFormat, curves: FormatCurves) -> Chart:
    """Place every QB/RB/WR/TE the platform's dynasty list holds, in list order, and
    value him by the curve."""
    listed = sorted(
        (
            p
            for p in listed_players(rows, LIST_FIELD[fmt])
            if p.position is not None and p.position.value in CHART_POSITIONS
        ),
        key=lambda p: (p.place, p.player_id),
    )
    players = tuple(
        ChartPlayer(
            player_id=p.player_id,
            name=p.name or p.player_id,
            position=p.position.value if p.position is not None else "",
            team=p.nfl_team,
            place=index,
            value=round(curves.players.at(index), 1),
        )
        for index, p in enumerate(listed, 1)
    )
    return Chart(format=fmt, players=players, curves=curves)


# ------------------------------------------------------------------------ trade check


@dataclass(frozen=True, slots=True)
class PickAsset:
    season: int
    round: int
    slot: int | None = None


@dataclass(frozen=True, slots=True)
class SideItem:
    label: str
    value: float
    player_id: str | None = None


@dataclass(frozen=True, slots=True)
class Side:
    items: tuple[SideItem, ...]
    total: float


@dataclass(frozen=True, slots=True)
class TradeVerdict:
    sides: tuple[Side, Side]
    favored: int | None
    """0 or 1: the side the chart says gets more; ``None`` when it's even."""
    lead: float
    """The favored side's lead as a share of its total (0 when even)."""
    right_share: float | None
    """On held-out seasons, how often made-up trades with at least this lead really went
    to the favored side (``None`` when even)."""
    unknown: tuple[str, ...]
    """Player ids the chart doesn't list (counted as 0)."""


EVEN_LEAD = 0.1
"""Below this lead a trade is called about even: on held-out seasons the chart picked
the right side of such close trades only a little more often than a coin."""


def pick_label(pick: PickAsset, teams: int) -> str:
    if pick.slot is None:
        return f"{pick.season} round {pick.round} pick"
    return f"{pick.season} pick {pick.round}.{pick.slot:02d}"


def check_trade(
    chart: Chart,
    sides: Sequence[tuple[Sequence[str], Sequence[PickAsset]]],
    *,
    teams: int = TEAMS,
) -> TradeVerdict:
    """Value each side (players by the chart, picks by the pick curve) and say which
    gets more, with how often such a lead held up on held-out seasons."""
    if len(sides) != 2:
        raise ValueError("a trade has two sides")
    built: list[Side] = []
    unknown: list[str] = []
    for player_ids, picks in sides:
        if len(player_ids) + len(picks) > MAX_SIDE_ITEMS:
            raise ValueError(f"at most {MAX_SIDE_ITEMS} players and picks a side")
        items: list[SideItem] = []
        for player_id in dict.fromkeys(player_ids):
            player = chart.player(player_id)
            if player is None:
                unknown.append(player_id)
                items.append(SideItem(label=player_id, value=0.0, player_id=player_id))
            else:
                items.append(SideItem(label=player.name, value=player.value, player_id=player_id))
        for pick in picks:
            value = chart.pick_value(pick.round, pick.slot, teams)
            items.append(SideItem(label=pick_label(pick, teams), value=round(value, 1)))
        built.append(Side(items=tuple(items), total=round(sum(i.value for i in items), 1)))
    first, second = built
    bigger = max(first.total, second.total)
    lead = abs(first.total - second.total) / bigger if bigger > 0 else 0.0
    if lead < EVEN_LEAD:
        return TradeVerdict((first, second), None, round(lead, 3), None, tuple(unknown))
    favored = 0 if first.total > second.total else 1
    return TradeVerdict(
        (first, second),
        favored,
        round(lead, 3),
        right_share(chart.curves.margins, lead),
        tuple(unknown),
    )


def right_share(margins: Sequence[MarginRow], lead: float) -> float | None:
    rows = [m for m in margins if lead >= m.lead and m.trades > 0]
    return max(rows, key=lambda m: m.lead).right if rows else None
