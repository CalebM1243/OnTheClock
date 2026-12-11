"""When was a projections payload made? Compare the ADP it carries with the corpus's
ADP week by week.

Sleeper stamps season projections with the date they were last touched, which for a
past season is after the season ended, so the stamp can't say whether the numbers are a
preseason view. The ADP the payload carries (``adp_ppr``) can: draft positions move
all summer with news, so the ADP of the drafts of one week agrees with the payload best
in the week the payload's ADP was taken. A payload whose ADP agrees best with late
August drafts, and worse with every later week, was made before the season.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict
from scipy.stats import spearmanr

from ontheclock.adapters.sleeper.projections import SleeperStatRow
from ontheclock.domain.enums import DraftType, LeagueKind
from ontheclock.prediction.adp import compute_adp
from ontheclock.prediction.corpus import CorpusDraft

NO_ADP = 999.0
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
    out: dict[str, float] = {}
    for row in rows:
        value = row.stats.get(key)
        if value is not None and 0 < value < NO_ADP:
            out[row.player_id] = value
    return out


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
    if top < MIN_PLAYERS:
        raise ValueError(f"top must be at least {MIN_PLAYERS}")
    by_week: dict[str, list[CorpusDraft]] = defaultdict(list)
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
            by_week[draft.start_week].append(draft)
    out: list[WeekAgreement] = []
    for week in sorted(by_week):
        group = by_week[week]
        if len(group) < min_drafts:
            continue
        table = compute_adp(group)
        pairs = [(e.adp, adp[e.player_id]) for e in table.entries[:top] if e.player_id in adp]
        if len(pairs) < MIN_PLAYERS:
            continue
        ours: Sequence[float] = [a for a, _ in pairs]
        theirs: Sequence[float] = [b for _, b in pairs]
        out.append(
            WeekAgreement(
                week=week,
                drafts=len(group),
                players=len(pairs),
                spearman=round(float(spearmanr(ours, theirs).statistic), 4),
                mean_gap=round(sum(abs(a - b) for a, b in pairs) / len(pairs), 2),
            )
        )
    return out
