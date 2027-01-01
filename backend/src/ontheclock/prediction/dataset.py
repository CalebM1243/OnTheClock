"""Which corpus drafts are used, and for what.

* **Usable**: finished snake or linear drafts with every pick, in the size range and
  league kinds we model (auction is a later phase; mocks and dynasty are excluded by
  default), not a dynasty or IDP draft under another name (see :func:`format_problem`),
  and not a deep board (see :data:`MAX_ROUNDS`). :func:`left_out_reason` says why a
  draft is not used.
* **ADP half vs model half**: each draft is assigned by a hash of its id to one of two
  disjoint sets. ADP comes only from the ADP half (and there only from drafts without
  kept players, held in weeks before the draft it is used for); models are fitted and
  tested only on the model half, so a test draft never contributes to the ADP it is
  scored with.
* **Train vs test seasons**: models are fitted on earlier seasons and tested on a later
  one, like predicting a new year.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ontheclock.domain.enums import DraftType, LeagueKind, RosterSlot
from ontheclock.prediction.adp import AdpAccumulator, AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.state import DraftSpec, limits_array, limits_kept
from ontheclock.prediction.universe import G, Universe, group_of, universe_size_for

MAX_ROUNDS = 22
"""Boards deeper than this are left out of ADP, training and past-draft reading by
default. Live prediction goes deeper (``live.LIVE_MAX_ROUNDS``).

Measured on the first real corpus with ``predict formats`` (week against week): boards
of 17 to 22 rounds draft like ordinary ones (1 to 4 picks apart over the top 100
players), but superflex boards of 23 rounds or more do not, in any of three seasons (5
to 12 picks apart, 4 to 6 times what chance gives; starting quarterbacks go 20 to 30
picks later). They are leagues of their own kind: typically 26 rounds, 10 teams, no
kicker or defense, 15 bench spots and a tight-end premium. Most look like best-ball
leagues rather than dynasty startups (issue #395): their player order is nearer redraft
ADP than dynasty ADP. They were 59% of the superflex drafts, so
pooled they would have set the superflex ADP for everyone. One-QB boards that deep are
few (3% of the corpus) and are left out with them, to keep the rule one number."""

MAX_RECEPTION_POINTS = 5.0
"""Points per reception (and the tight-end bonus) above this are not a scoring format
but a joke or a typing mistake; a real crawl had a tight-end bonus of 99,999."""


MIN_TEAMS, MAX_TEAMS = 8, 16
"""League sizes the models are fitted on. A 4-team or a 20-team draft runs differently
(how long a player lasts between a team's picks is most of what is predicted), and the
corpus has too few of them to learn from."""


@dataclass(frozen=True)
class DatasetConfig:
    min_teams: int = MIN_TEAMS
    max_teams: int = MAX_TEAMS
    max_rounds: int | None = MAX_ROUNDS
    """Deeper boards are left out; ``None`` for no limit."""
    include_mocks: bool = False
    league_kinds: frozenset[LeagueKind] = frozenset({LeagueKind.REDRAFT, LeagueKind.KEEPER})
    adp_share: float = 0.5
    """Share of drafts (by id hash) used only for ADP."""
    min_adp_drafts: int = 30
    """An ADP table is built only from at least this many drafts. A scoring format with
    fewer falls back to the season's table over all formats; with too few for that as
    well, the draft has no ADP and is left out."""
    min_adp_share: float = 0.05
    adp_week_decay: float = 1.0
    """How much a week's ADP drafts count, per week of age, against the latest week's:
    1.0 counts every draft of the season alike (cumulative tables); 0.7 makes a draft
    from two weeks before count about half, so players whose ADP moves late are placed
    where rooms take them now. Undated drafts count as the latest week."""
    adp_kept_drafts: int = 100
    """Older weeks together are never weighed down to less than this many drafts' worth
    (or than they were). Without it the one or two drafts of a week in December count for
    nearly everything, and the table of a season of thousands is that one draft, as the
    2026 tables were at a decay of 0.2. No effect at a decay of 1.0."""

    def __post_init__(self) -> None:
        if not 0 < self.adp_share < 1:
            raise ValueError("adp_share must be in (0, 1)")
        if not 0 < self.adp_week_decay <= 1:
            raise ValueError("adp_week_decay must be in (0, 1]")
        if self.adp_kept_drafts < 0:
            raise ValueError("adp_kept_drafts must be >= 0")
        if self.max_rounds is not None and self.max_rounds < 1:
            raise ValueError("max_rounds must be >= 1 (or None for no limit)")


IDP_SLOTS = frozenset({RosterSlot.DL, RosterSlot.LB, RosterSlot.DB, RosterSlot.IDP_FLEX})


def defender_spots(slots: Iterable[str]) -> int:
    """How many starting spots take individual defenders (DL, LB, DB, IDP flex), counted
    in a ``roster_positions`` list. A team defense (``DEF``) is not one of them."""
    names = {slot.value for slot in IDP_SLOTS}
    return sum(1 for slot in slots if slot in names)


KNOWN_LEAGUE_TYPES = frozenset({0, 1, 2})
"""Sleeper's documented league types (redraft, keeper, dynasty)."""

DYNASTY_RANKINGS = "dynasty rankings"
IDP = "idp"
UNKNOWN_LEAGUE_TYPE = "unknown league type"
ODD_SCORING = "scoring out of range"
DEEP_BOARD = "deep board"


def scoring_in_range(ppr: float, te_premium: float) -> bool:
    return 0 <= ppr <= MAX_RECEPTION_POINTS and 0 <= te_premium <= MAX_RECEPTION_POINTS


def format_problem(draft: CorpusDraft) -> str | None:
    """Why this draft is not the kind of draft the models are about, whatever its league
    calls itself; ``None`` if nothing is wrong with it.

    The league's type alone is not enough. Real crawls showed leagues set up as redraft
    or keeper whose draft room ran on dynasty rankings (the draft's own ``scoring_type``
    says so: ``dynasty_2qb``, ``dynasty_ppr``...). Those are startup drafts: rookies go
    early, older players late, and the room's own list (what autopick and most managers
    follow) is a different list. Trained on, they bend the ADP of their scoring format
    for everyone else. The same goes for IDP drafts, where a third of the picks are
    players the models have no place for.

    * ``dynasty rankings``: the draft's scoring label names dynasty.
    * ``idp``: the label names IDP, or the lineup has defensive-player slots.
    * ``unknown league type``: the platform gave a league type we have no name for
      (``league_kind`` could only guess "redraft" for it).
    * ``scoring out of range``: points per reception or the tight-end bonus is negative
      or above :data:`MAX_RECEPTION_POINTS`.
    """
    label = (draft.scoring_type or "").lower()
    if "dynasty" in label:
        return DYNASTY_RANKINGS
    if "idp" in label or any(draft.roster_slots.get(slot) for slot in IDP_SLOTS):
        return IDP
    if (
        draft.platform_league_type is not None
        and draft.platform_league_type not in KNOWN_LEAGUE_TYPES
    ):
        return UNKNOWN_LEAGUE_TYPE
    if not scoring_in_range(draft.ppr, draft.te_premium):
        return ODD_SCORING
    return None


def left_out_reason(draft: CorpusDraft, config: DatasetConfig) -> str | None:
    """Why a draft is not used for ADP, training or testing (a short label, the same
    for every draft left out for that reason), or ``None`` if it is used."""
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return f"{draft.draft_type.value} draft"
    if draft.is_mock:
        if not config.include_mocks:
            return "mock"
    elif draft.league_kind not in config.league_kinds:
        return f"{draft.league_kind.value} league"
    problem = format_problem(draft)
    if problem == DYNASTY_RANKINGS and LeagueKind.DYNASTY in config.league_kinds:
        problem = None  # whoever asks for dynasty leagues asks for dynasty drafts
    if problem is not None:
        return problem
    if not config.min_teams <= draft.teams <= config.max_teams:
        return "team count"
    if config.max_rounds is not None and draft.rounds > config.max_rounds:
        return DEEP_BOARD
    if not draft.is_complete:
        return "not complete"
    return None


def is_usable(draft: CorpusDraft, config: DatasetConfig) -> bool:
    return left_out_reason(draft, config) is None


def hash_uniform(draft: CorpusDraft, purpose: str = "") -> float:
    """A number in [0, 1) fixed by the draft's id and ``purpose``. Splitting and sampling
    by it gives the same answer on every run and in any corpus order, and different
    purposes are independent of each other."""
    digest = hashlib.sha256(f"{purpose}:{draft.draft_hash}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def is_adp_draft(draft: CorpusDraft, share: float) -> bool:
    return hash_uniform(draft, "adp") < share


def weeks_between(earlier: str, later: str) -> int:
    """Calendar weeks from ISO week ``earlier`` to ``later`` (``"2026-W33"``), at least 0."""

    def monday(week: str) -> date:
        year, number = week.split("-W")
        return date.fromisocalendar(int(year), int(number), 1)

    return max((monday(later) - monday(earlier)).days // 7, 0)


@dataclass
class AdpBook:
    """ADP tables per season and scoring bucket, as they stood week by week.

    A draft must not be scored with an ADP that already knows what later drafts did
    (injuries, depth-chart news), and live we only ever know the drafts that are over.
    So a draft with a known start week gets the table built from the ADP drafts of
    **earlier weeks** of its season:

    1. its season and scoring bucket through the week before (``2026/ppr@2026-W32`` for
       a draft in week 33, or an earlier week if week 32 had no ADP drafts);
    2. else its season through an earlier week, all scoring formats pooled
       (``2026@2026-W32``);
    3. else nothing: the draft is left out rather than scored with later information.

    Drafts with kept players are not used for ADP at all (they are still fitted and
    tested on): with the best players off the board, everyone else goes earlier than
    they would in a full draft, which would pull the whole table forward.

    The whole-season tables (``2026/ppr``, then ``2026``) hold everything, dated or
    not. They are what a live draft uses, and what a corpus draft with no start week
    falls back to (which lets it see later drafts; the pipeline reports how many).
    Every table needs at least ``min_adp_drafts`` drafts.
    """

    tables: dict[str, AdpTable] = field(default_factory=dict)
    keeper_drafts_skipped: int = 0
    """Drafts :meth:`build` left out because they had kept players (not saved)."""

    @staticmethod
    def key(season: str, bucket: str | None = None, week: str | None = None) -> str:
        """``week`` is the last week included ("through week ...")."""
        base = season if bucket is None else f"{season}/{bucket}"
        return base if week is None else f"{base}@{week}"

    @classmethod
    def build(cls, drafts: Iterable[CorpusDraft], config: DatasetConfig) -> AdpBook:
        # One accumulator per (season, bucket or all, week or unknown).
        weekly: dict[tuple[str, str | None], dict[str | None, AdpAccumulator]] = {}
        skipped = 0
        for draft in drafts:
            if any(pick.is_keeper for pick in draft.picks):
                skipped += 1
                continue
            for bucket in (draft.scoring_bucket, None):
                by_week = weekly.setdefault((draft.season, bucket), {})
                by_week.setdefault(draft.start_week, AdpAccumulator()).add(draft)
        book = cls(keeper_drafts_skipped=skipped)
        for (season, bucket), by_week in weekly.items():
            running = AdpAccumulator()
            last: str | None = None
            for week in sorted(w for w in by_week if w is not None):
                if last is not None and running.weight > 0:
                    running.decay(
                        max(
                            config.adp_week_decay ** weeks_between(last, week),
                            min(1.0, config.adp_kept_drafts / running.weight),
                        )
                    )
                last = week
                running.absorb(by_week[week])
                if running.drafts >= config.min_adp_drafts:
                    running.key = cls.key(season, bucket, week)
                    book.tables[running.key] = running.table(min_share=config.min_adp_share)
            if None in by_week:
                running.absorb(by_week[None])
            if running.drafts >= config.min_adp_drafts:
                running.key = cls.key(season, bucket)
                book.tables[running.key] = running.table(min_share=config.min_adp_share)
        return book

    def to_dict(self, *, history: bool = True) -> dict[str, Any]:
        """``history=False`` keeps only the whole-season tables, which is all a live
        draft needs (the week-by-week ones are for fitting and testing)."""
        return {
            key: table.model_dump(mode="json")
            for key, table in self.tables.items()
            if history or "@" not in key
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AdpBook:
        return cls({key: AdpTable.model_validate(value) for key, value in data.items()})

    def table_for(self, draft: CorpusDraft) -> AdpTable | None:
        return self.lookup(draft.season, draft.scoring_bucket, draft.start_week)

    def lookup(self, season: str, bucket: str, week: str | None = None) -> AdpTable | None:
        """The table for a draft of ``season`` and ``bucket`` held in ``week``: what was
        known before that week. With no week, everything known about the season."""
        bases = (self.key(season, bucket), self.key(season))
        if week is None:
            return next((self.tables[b] for b in bases if b in self.tables), None)
        for base in bases:
            prefix = f"{base}@"
            earlier = [
                key[len(prefix) :]
                for key in self.tables
                if key.startswith(prefix) and key[len(prefix) :] < week
            ]
            if earlier:
                return self.tables[f"{prefix}{max(earlier)}"]
        return None


def spec_for(draft: CorpusDraft) -> DraftSpec:
    """Pick order from the draft's own picks (exact, traded picks included).

    The draft's position limits are applied only if its own picks kept to them: a
    corpus draft is read after it finished, and a team over a limit shows the limit was
    not what the draft room enforced (see :func:`~ontheclock.prediction.state.limits_kept`)."""
    order = [0] * draft.total_picks
    for pick in draft.picks:
        if pick.pick_no <= draft.total_picks:
            order[pick.pick_no - 1] = pick.team - 1
    spec = DraftSpec.build(
        teams=draft.teams,
        rounds=draft.rounds,
        roster_slots=draft.lineup,
        draft_type=draft.draft_type,
        reversal_round=draft.reversal_round,
        order=order,
        position_limits=draft.position_limits,
    )
    kept = limits_kept(spec.limits, _held(draft))
    return spec if kept is spec.limits else replace(spec, limits=kept)


def _held(draft: CorpusDraft) -> NDArray[np.int64]:
    """(teams, G) players of each position group every team drafted (kept players are
    not counted towards a limit, see :meth:`BatchState.open_to`)."""
    counts = np.zeros((draft.teams, G), dtype=np.int64)
    for pick in draft.picks:
        if pick.pick_no <= draft.total_picks and not pick.is_keeper:
            counts[pick.team - 1, group_of(pick.position)] += 1
    return counts


def position_limit_status(draft: CorpusDraft) -> str:
    """What is known about the draft's position limits, for ``predict stats``."""
    if draft.position_limits is None:
        return "not recorded"
    limits = limits_array(draft.position_limits)
    if limits is None:
        return "none"
    kept = limits_kept(limits, _held(draft))
    return "kept to" if kept is limits else "broken by the draft's own picks"


def universe_for(draft: CorpusDraft, table: AdpTable) -> Universe:
    size = universe_size_for(draft.total_picks, len(table.entries))
    return Universe.from_adp(table, size=size)
