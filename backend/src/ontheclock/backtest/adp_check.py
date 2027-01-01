"""When was a projections payload made? Compare the ADP it carries with the corpus's
ADP week by week.

Sleeper stamps season projections with the date they were last touched, which for a
past season is after the season ended, so the stamp can't say whether the numbers are a
preseason view. The ADP the payload carries (``adp_ppr``) can: draft positions move
all summer with news, so the ADP of the drafts of one week agrees with the payload best
in the week the payload's ADP was taken. A payload whose ADP agrees best with late
August drafts, and worse with every later week, was made before the season.

That dates the ADP. :func:`leak_check` tests the projected points themselves: points
revised during the season rank the season's results much better than the preseason
ADP beside them.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict

from ontheclock.adapters.sleeper.projections import (
    NOT_LISTED,
    SleeperStatRow,
    listed_places,
    position_of,
)
from ontheclock.domain.enums import DraftType, LeagueKind, Position
from ontheclock.prediction.adp import AdpAccumulator
from ontheclock.prediction.corpus import CorpusDraft

NO_ADP = NOT_LISTED
"""What the payload gives a player nobody drafts."""
MIN_PLAYERS = 10


class WeekAgreement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    week: str
    drafts: int
    players: int
    """Players of the week's top ``top`` by corpus ADP that the payload ranks too."""
    spearman: float
    """Rank agreement of the two ADPs over those players (1 is the same order)."""
    mean_gap: float
    """Mean distance between the two, in 12-team picks."""


def payload_adp(rows: Iterable[SleeperStatRow], key: str = "adp_ppr") -> dict[str, float]:
    """The payload's ADP per player id, for players it says are drafted."""
    return listed_places(rows, key)


def adp_agreement(
    drafts: Iterable[CorpusDraft],
    adp: dict[str, float],
    *,
    season: str,
    bucket: str = "ppr",
    top: int = 150,
    min_drafts: int = 5,
) -> list[WeekAgreement]:
    """Per ISO week of ``season``, how well the ADP of that week's ``bucket`` drafts
    agrees with ``adp`` over the week's ``top`` players. Weeks with fewer than
    ``min_drafts`` drafts are left out (too noisy to read)."""
    from scipy.stats import spearmanr  # 23 MB of memory: only for this

    if top < MIN_PLAYERS:
        raise ValueError(f"top must be at least {MIN_PLAYERS}")
    # One running ADP per week, not the drafts themselves: a big corpus holds thousands
    # of one season's drafts, at about 250 kB each once read.
    by_week: dict[str, AdpAccumulator] = defaultdict(AdpAccumulator)
    for draft in drafts:
        if (
            draft.season == season
            and draft.start_week is not None
            and draft.scoring_bucket == bucket
            and draft.draft_type is DraftType.SNAKE
            and draft.league_kind in (LeagueKind.REDRAFT, LeagueKind.MOCK)
            and draft.is_complete
            and not any(pick.is_keeper for pick in draft.picks)
        ):
            by_week[draft.start_week].add(draft)
    out: list[WeekAgreement] = []
    for week in sorted(by_week):
        group = by_week[week]
        if group.drafts < min_drafts:
            continue
        table = group.table(min_share=0.05)
        pairs = [(e.adp, adp[e.player_id]) for e in table.entries[:top] if e.player_id in adp]
        if len(pairs) < MIN_PLAYERS:
            continue
        ours: Sequence[float] = [a for a, _ in pairs]
        theirs: Sequence[float] = [b for _, b in pairs]
        out.append(
            WeekAgreement(
                week=week,
                drafts=group.drafts,
                players=len(pairs),
                spearman=round(float(spearmanr(ours, theirs).statistic), 4),
                mean_gap=round(sum(abs(a - b) for a, b in pairs) / len(pairs), 2),
            )
        )
    return out


LEAK_TOPS: dict[Position, int] = {
    Position.QB: 24,
    Position.RB: 40,
    Position.WR: 50,
    Position.TE: 15,
}
"""How many players per position, by the payload's ADP, the leak check compares."""


class PositionAgreement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    position: Position
    players: int
    projections: float
    """Rank agreement of projected points with the season's actual points."""
    adp: float
    """Rank agreement of the payload's ADP with the season's actual points."""


def leak_check(
    projections: Sequence[SleeperStatRow],
    actual: dict[str, float],
    *,
    adp_key: str = "adp_ppr",
    points_key: str = "pts_ppr",
    tops: dict[Position, int] | None = None,
) -> list[PositionAgreement]:
    """Per position, how well the payload's projected points and its ADP each rank the
    players' actual season (``actual``: points per player id).

    Preseason projections and preseason ADP know the same things, so within a position
    they predict the season about equally well. Projections revised during the season
    know who got hurt or lost his job, and rank the season clearly better than the
    ADP sitting next to them in the same payload.
    """
    from scipy.stats import spearmanr  # 23 MB of memory: only for this

    out = []
    for position, top in (tops or LEAK_TOPS).items():
        rows = [
            row
            for row in projections
            if position_of(row) is position
            and 0 < row.stats.get(adp_key, NO_ADP) < NO_ADP
            and points_key in row.stats
        ]
        rows.sort(key=lambda row: row.stats[adp_key])
        rows = rows[:top]
        if len(rows) < MIN_PLAYERS:
            continue
        season = [actual.get(row.player_id, 0.0) for row in rows]
        out.append(
            PositionAgreement(
                position=position,
                players=len(rows),
                projections=round(
                    float(spearmanr([row.stats[points_key] for row in rows], season).statistic), 3
                ),
                adp=round(
                    float(spearmanr([-row.stats[adp_key] for row in rows], season).statistic), 3
                ),
            )
        )
    return out
