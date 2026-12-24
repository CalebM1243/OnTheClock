"""Where each manager starts: draft-style probabilities from their past drafts.

With no history every manager starts from the model's population shares, and the live
update moves them pick by pick (:class:`ontheclock.prediction.live.LivePredictor`).
Past drafts by the same person let us start closer:

1. replay a past draft and run that manager's picks through the same Bayes update as
   the live one. The result is a *leaning*: the style probabilities that draft alone
   points to;
2. blend it with the population shares::

       start = (1 - W) * population + W * leaning

   ``W`` is small and capped. One draft is about 15 picks, enough to hint at a style
   but not to trust it, and people change strategy between years. Because the blend is
   a mixture, every style keeps at least ``(1 - W)`` of its population share, so the
   picks in the draft being watched can always override the history.

How much one past draft pulls (all guesses from the design doc, to be tuned with
:mod:`ontheclock.prediction.history_check` on held-out drafts):

* same league, an earlier season: 0.3;
* another league with the same format: 0.15; a different format: 0.06 (these two are
  for cross-league profiles);
* halved for every season further back than the last one;
* scaled down when the manager made only a few picks in it, and ignored below 4.

Weights of several drafts add up, to at most 0.6 in total.

Nothing is fitted to a league or a person: history only chooses the starting
probabilities, so one season cannot overfit the model. Managers are matched by platform
account, never by team name, team id or draft slot, which change every year. A new
manager has no history and starts from the population shares; the history of a manager
who left is ignored.

Past drafts are passed in the corpus format with ``team_managers`` holding whatever
account key the caller matches on. For live use those are raw account ids: they stay in
memory for the length of the request and are never written anywhere.
"""

from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.special import logsumexp

from ontheclock.domain.enums import DraftType
from ontheclock.domain.models import DomainModel, DraftContext
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import (
    DYNASTY_RANKINGS,
    IDP,
    ODD_SCORING,
    UNKNOWN_LEAGUE_TYPE,
    AdpBook,
    DatasetConfig,
    format_problem,
    is_usable,
    spec_for,
    universe_for,
)
from ontheclock.prediction.leans import Lean, build_leans, leans_enabled
from ontheclock.prediction.models import MAX_SURPRISE, LogitMixture, PickModel
from ontheclock.prediction.training import replay

Array = NDArray[np.float64]

log = logging.getLogger(__name__)


class EvidenceKind(StrEnum):
    """How close a past draft is to the one being predicted."""

    LEAGUE = "league"
    """The same league in an earlier season: same leaguemates, settings and stakes."""
    SAME_FORMAT = "same_format"
    """Another league with the same format: the same person in a different room."""
    OTHER_FORMAT = "other_format"
    """Another league with a different format: habits transfer poorly."""


@dataclass(frozen=True)
class PriorConfig:
    league_weight: float = 0.3
    same_format_weight: float = 0.15
    other_format_weight: float = 0.06
    season_decay: float = 0.5
    """Factor per season further back than the last one."""
    max_weight: float = 0.6
    """Cap on the total pull away from the population shares."""
    min_picks: int = 4
    """A draft where the manager made fewer picks than this says nothing."""
    full_picks: int = 10
    """Picks in a draft for it to count in full; fewer count in proportion."""
    max_drafts: int = 6
    """Most recent drafts used per manager."""
    apart: bool = True
    """With a model that shares beliefs across a room: keep what the history says
    about the manager on top of the shared start (:class:`ontheclock.prediction.room.
    Apart`). ``False`` is the form before it, where the history only moves the team's
    own start and the room all but replaces it; kept so the two can be held against
    each other (:mod:`ontheclock.prediction.history_check`)."""

    def __post_init__(self) -> None:
        weights = (self.league_weight, self.same_format_weight, self.other_format_weight)
        if min(weights) < 0 or max(weights) > 1:
            raise ValueError("weights must be in [0, 1]")
        if not 0 <= self.max_weight < 1:
            raise ValueError("max_weight must be in [0, 1): history may never decide alone")
        if not 0 < self.season_decay <= 1:
            raise ValueError("season_decay must be in (0, 1]")
        if self.min_picks < 1 or self.full_picks < self.min_picks or self.max_drafts < 1:
            raise ValueError("need 1 <= min_picks <= full_picks and max_drafts >= 1")

    def weight_of(self, kind: EvidenceKind) -> float:
        return {
            EvidenceKind.LEAGUE: self.league_weight,
            EvidenceKind.SAME_FORMAT: self.same_format_weight,
            EvidenceKind.OTHER_FORMAT: self.other_format_weight,
        }[kind]

    def scaled(self, factor: float) -> PriorConfig:
        """The same config with every per-draft weight multiplied by ``factor`` (each
        still at most 1; the total cap is unchanged). For trying other strengths."""
        if factor < 0:
            raise ValueError("factor must be >= 0")
        return replace(
            self,
            league_weight=min(self.league_weight * factor, 1.0),
            same_format_weight=min(self.same_format_weight * factor, 1.0),
            other_format_weight=min(self.other_format_weight * factor, 1.0),
        )


@dataclass(frozen=True)
class StyleEvidence:
    """What one past draft says about one manager's style."""

    account: str
    season: str
    kind: EvidenceKind
    picks: int
    """The manager's picks in that draft that the model could score."""
    log_likelihood: Array
    """Per style: the summed log-probability of those picks."""


@dataclass(frozen=True)
class PastDraft:
    draft: CorpusDraft
    kind: EvidenceKind = EvidenceKind.LEAGUE


def closeness(
    current: Iterable[str | None], past: Iterable[str | None], *, same_format: bool
) -> EvidenceKind:
    """How close a past draft is to the one being predicted, from the two drafts'
    manager accounts and whether their formats match.

    A past draft counts as the **same league** when at least half of the current
    draft's managers (and at least two) were in it. That covers a league that was
    created afresh instead of renewed, which leaves no link between its seasons, and
    it is the only test available in the training corpus, which stores no link at all.
    Used by the live readers and by the held-out check, so both mean the same thing.
    """
    mine = {account for account in current if account}
    shared = len(mine & {account for account in past if account})
    if mine and shared >= max(2, math.ceil(len(mine) / 2)):
        return EvidenceKind.LEAGUE
    return EvidenceKind.SAME_FORMAT if same_format else EvidenceKind.OTHER_FORMAT


# ------------------------------------------------------------------------ evidence


_FORMAT_PROBLEMS = {
    DYNASTY_RANKINGS: "it was drafted from dynasty rankings",
    IDP: "it was an IDP draft",
    UNKNOWN_LEAGUE_TYPE: "its league is of a type the model was not trained on",
    ODD_SCORING: "its scoring is outside anything the model was trained on",
}


def unusable_reason(draft: CorpusDraft, dataset: DatasetConfig | None = None) -> str | None:
    """Why a past draft can't be replayed for evidence, or ``None`` if it can.

    These are the training corpus's own filters (:func:`dataset.is_usable`), so the
    model is only asked about the kinds of draft it was fitted on."""
    dataset = dataset or DatasetConfig()
    if draft.draft_type not in (DraftType.SNAKE, DraftType.LINEAR):
        return f"{draft.draft_type} drafts are not predicted yet"
    if not draft.is_complete:
        return "the draft was not finished"
    if draft.is_mock:
        if not dataset.include_mocks:
            return "mock drafts are not used"
    elif draft.league_kind not in dataset.league_kinds:
        return f"the model was not trained on {draft.league_kind} leagues"
    if problem := format_problem(draft):
        return _FORMAT_PROBLEMS.get(problem, problem)
    if not dataset.min_teams <= draft.teams <= dataset.max_teams:
        return (
            f"it had {draft.teams} teams (the model was trained on {dataset.min_teams} "
            f"to {dataset.max_teams})"
        )
    if dataset.max_rounds is not None and draft.rounds > dataset.max_rounds:
        return (
            f"it had {draft.rounds} rounds (the model was trained on boards of up to "
            f"{dataset.max_rounds})"
        )
    if is_usable(draft, dataset):
        return None
    return "the model was not trained on drafts like it"  # pragma: no cover - same rules


def draft_evidence(
    model: LogitMixture,
    draft: CorpusDraft,
    table: AdpTable,
    kind: EvidenceKind = EvidenceKind.LEAGUE,
    *,
    accounts: Collection[str] | None = None,
    dataset: DatasetConfig | None = None,
) -> dict[str, StyleEvidence]:
    """Evidence about every manager of ``draft`` (only ``accounts``, if given), by
    account key. Kept players and players the ADP table doesn't know are not choices
    the model can score, so they don't count. An account running several teams in the
    draft gets all their picks. ``dataset`` holds the filters the model was trained
    with (see :func:`unusable_reason`)."""
    if unusable_reason(draft, dataset) is not None or not table.entries:
        return {}
    account_of_team = {
        slot - 1: account
        for slot, account in draft.team_managers.items()
        if account and (accounts is None or account in accounts)
    }
    if not account_of_team:
        return {}
    universe, spec = universe_for(draft, table), spec_for(draft)
    totals: dict[str, Array] = {}
    counts: dict[str, int] = {}
    for step in replay(draft, universe, spec):
        account = account_of_team.get(step.team)
        if account is None or step.pick.is_keeper or step.chosen < 0:
            continue
        per_style = model.component_log_probs(universe, step.state, step.team, step.pick.pick_no)
        seen = np.maximum(per_style[:, 0, step.chosen], -MAX_SURPRISE)
        totals[account] = totals[account] + seen if account in totals else seen
        counts[account] = counts.get(account, 0) + 1
    return {
        account: StyleEvidence(account, draft.season, kind, counts[account], total)
        for account, total in totals.items()
    }


def leaning(model: LogitMixture, evidence: StyleEvidence) -> Array:
    """Style probabilities that one past draft alone points to (starting from the
    population shares)."""
    post = model.log_prior + evidence.log_likelihood
    return np.asarray(np.exp(post - logsumexp(post)))


def _age(current_season: str, season: str) -> int | None:
    """Seasons further back than the last one (0 for last season or this one), or
    ``None`` for a season after the current one, which can't be history."""
    if not all(s.isdecimal() and len(s) <= 4 for s in (current_season, season)):
        return 0  # not a year int() reads (it refuses "²" and past 4,300 digits)
    back = int(current_season) - int(season)
    return None if back < 0 else max(back - 1, 0)


def evidence_weight(evidence: StyleEvidence, config: PriorConfig, current_season: str) -> float:
    """How much this draft pulls on the starting point, before the total cap."""
    age = _age(current_season, evidence.season)
    if age is None or evidence.picks < config.min_picks:
        return 0.0
    fullness = min(evidence.picks / config.full_picks, 1.0)
    return float(config.weight_of(evidence.kind) * config.season_decay**age * fullness)


def from_league(
    evidence: Iterable[StyleEvidence], current_season: str, config: PriorConfig | None = None
) -> bool:
    """Whether any of ``evidence`` that counts is a past draft of this same league."""
    config = config or PriorConfig()
    return any(
        e.kind is EvidenceKind.LEAGUE and evidence_weight(e, config, current_season) > 0
        for e in evidence
    )


class Starts(dict[str, Array]):
    """:func:`starting_points`' priors (manager id -> log-probabilities), which also
    say whose past drafts are this league's own: what a model that shares beliefs
    across the room needs to keep each history apart from the room. ``leans`` holds,
    per manager id, what his earlier drafts of this season say about players
    (:mod:`ontheclock.prediction.leans`): kept in memory for the draft only."""

    def __init__(
        self,
        priors: Mapping[str, Array] | None = None,
        same_league: Iterable[str] = (),
        leans: Mapping[str, Lean] | None = None,
    ) -> None:
        super().__init__(priors or {})
        self.same_league = frozenset(same_league)
        self.leans: dict[str, Lean] = dict(leans or {})

    def without(self, manager_id: str) -> Starts:
        """These priors with one manager left out, still saying whose history is the
        league's own (a plain ``dict`` of them would lose that) and dropping his
        player leans too."""
        kept = {k: v for k, v in self.items() if k != manager_id}
        leans = {k: v for k, v in self.leans.items() if k != manager_id}
        return Starts(kept, self.same_league - {manager_id}, leans)


def blend(
    model: LogitMixture,
    evidence: Sequence[StyleEvidence],
    current_season: str,
    config: PriorConfig | None = None,
) -> tuple[Array, float, int]:
    """A manager's starting point: ``(log-probabilities, W, drafts used)``. With no
    usable evidence that is the population shares with ``W = 0``."""
    config = config or PriorConfig()
    weighted = [(evidence_weight(e, config, current_season), e) for e in evidence]
    # Most recent first, then the closest kind; the stable sort keeps the caller's order
    # among equals.
    usable = sorted(
        ((w, e) for w, e in weighted if w > 0),
        key=lambda item: (item[1].season, config.weight_of(item[1].kind)),
        reverse=True,
    )[: config.max_drafts]
    total = sum(w for w, _ in usable)
    if total <= 0:
        return model.log_prior.copy(), 0.0, 0
    pull = min(total, config.max_weight)
    mean_leaning = sum(w * leaning(model, e) for w, e in usable) / total
    start = (1.0 - pull) * model.shares + pull * mean_leaning
    return np.asarray(np.log(start / start.sum())), float(pull), len(usable)


# --------------------------------------------------------------------- live drafts


def _drafts(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _counted(notes: Iterable[str]) -> tuple[str, ...]:
    """Notes in first-seen order, a repeated one once with its count."""
    counts = Counter(notes)
    return tuple(note if n == 1 else f"{note} ({n} drafts)" for note, n in counts.items())


class ManagerStart(DomainModel):
    manager_id: str
    matched: bool
    """True if this manager's account was found in at least one past draft we could use."""
    drafts_used: int = 0
    picks_used: int = 0
    weight: float = Field(default=0.0, ge=0, le=1)
    """The pull ``W`` of history on this manager's starting point (0 = population)."""
    style_probabilities: tuple[float, ...] = ()
    habits: tuple[str, ...] = ()
    """What this manager's past drafts show, in words, for the panel ("Takes a QB
    early: 2 of 2 past drafts"); set by :mod:`ontheclock.sessions.habits`. Changes no
    prediction."""


class HistoryReport(DomainModel):
    """What history was found and used, so a wrong join is visible before the draft."""

    managers_total: int
    managers_matched: int
    drafts_used: int
    other_league_drafts: int = 0
    """How many of ``drafts_used`` come from the managers' other leagues (cross-league
    profiles); the rest are this league's earlier seasons."""
    seasons: tuple[str, ...] = ()
    """Seasons of the past drafts that were used, newest first."""
    notes: tuple[str, ...] = ()
    """Why something was left out."""
    managers: tuple[ManagerStart, ...] = ()

    def summary(self) -> str:
        if self.drafts_used == 0:
            reason = f" ({self.notes[0]})" if self.notes else ""
            return f"past drafts: none used{reason}"
        matched = f"{self.managers_matched} of {self.managers_total} managers matched in"
        seasons = ", ".join(self.seasons)
        own = self.drafts_used - self.other_league_drafts
        if self.other_league_drafts == 0:
            return f"league history: {matched} {_drafts(own, 'past draft')} ({seasons})"
        other = _drafts(self.other_league_drafts, "draft") + " from their other leagues"
        if own == 0:
            return f"past drafts: {matched} {other} ({seasons})"
        return f"past drafts: {matched} {_drafts(own, 'league draft')} and {other} ({seasons})"


def _manager_starts(
    model: LogitMixture,
    by_account: Mapping[str, Sequence[str]],
    evidence: Mapping[str, Sequence[StyleEvidence]],
    season: str,
    config: PriorConfig,
    leans: Mapping[str, Lean] | None = None,
) -> tuple[dict[str, Array], dict[str, ManagerStart]]:
    """The priors :func:`starting_points` returns and each manager's line of its
    report, from the evidence found per account."""
    priors: dict[str, Array] = {}
    league: set[str] = set()
    starts: dict[str, ManagerStart] = {}
    manager_leans: dict[str, Lean] = {}
    for account, manager_ids in by_account.items():
        if leans and account in leans:
            manager_leans.update({manager_id: leans[account] for manager_id in manager_ids})
        items = evidence.get(account, [])
        log_start, pull, used = blend(model, items, season, config)
        for manager_id in manager_ids:
            if pull > 0:
                priors[manager_id] = log_start
                if from_league(items, season, config):
                    league.add(manager_id)
            starts[manager_id] = ManagerStart(
                manager_id=manager_id,
                matched=bool(items),
                drafts_used=used,
                picks_used=sum(e.picks for e in items),
                weight=round(pull, 4),
                style_probabilities=tuple(round(float(p), 4) for p in np.exp(log_start)),
            )
    return (Starts(priors, league, manager_leans) if config.apart else priors), starts


def _recent_first(drafts: Iterable[CorpusDraft]) -> list[CorpusDraft]:
    """``drafts`` with the latest start week first (those without one last)."""
    return sorted(drafts, key=lambda d: d.start_week or "", reverse=True)


def starting_points(
    model: PickModel,
    context: DraftContext,
    history: Sequence[PastDraft],
    book: AdpBook,
    config: PriorConfig | None = None,
    *,
    dataset: DatasetConfig | None = None,
    exclude: Collection[str] = (),
) -> tuple[dict[str, Array], HistoryReport]:
    """Starting style probabilities for the managers of a live draft.

    Returns ``priors`` for :meth:`LivePredictor.predict` (manager id -> log
    probabilities; only managers whose history changed something; a :class:`Starts`
    unless ``config.apart`` is off) and a report of what was matched. Each past draft
    is replayed with its own season's ADP table from ``book``; a draft whose season has
    no table is left out and noted, and so is a draft of a kind the model was not
    trained on (``dataset``, by default the training defaults) or one that can't be
    replayed. History never raises for a bad past draft.

    Accounts in ``exclude`` (people who asked not to be profiled) start from the
    population whatever the past drafts hold, and the report does not single them out:
    they read as managers with no history.
    """
    config = config or PriorConfig()
    drafting = [m for m in context.managers if m.platform_id in context.slot_to_manager_id.values()]
    teams = drafting or list(context.managers)

    def report(notes: Sequence[str], **fields: object) -> HistoryReport:
        return HistoryReport.model_validate(
            {"managers_total": len(teams), "notes": tuple(notes), **fields}
        )

    empty = [ManagerStart(manager_id=m.platform_id, matched=False) for m in teams]
    if not isinstance(model, LogitMixture) or model.n_components < 2:
        note = "this model has no draft styles to start from"
        return {}, report([note], managers_matched=0, drafts_used=0, managers=empty)
    by_account: dict[str, list[str]] = {}
    for manager in teams:
        if manager.user_id:
            by_account.setdefault(manager.user_id, []).append(manager.platform_id)
    # Excluded accounts stay in the report, exactly as an account with no past drafts
    # would; they are only never read from a past draft.
    profiled = [account for account in by_account if account not in exclude]

    notes: list[str] = []
    evidence: dict[str, list[StyleEvidence]] = {}
    seasons: list[str] = []
    drafts_used = other_league_drafts = 0
    for past in history:
        draft = past.draft
        reason = unusable_reason(draft, dataset)
        table = book.lookup(draft.season, draft.scoring_bucket)
        if reason is None and (table is None or not table.entries):
            reason = f"no ADP for that season (scoring {draft.scoring_bucket})"
        if reason is None and _age(context.season, draft.season) is None:
            reason = "it is from a later season than this draft"
        if reason is not None or table is None:
            notes.append(f"{draft.season} draft left out: {reason}")
            continue
        try:
            found = draft_evidence(
                model, draft, table, past.kind, accounts=profiled, dataset=dataset
            )
        except (ValueError, KeyError, IndexError) as exc:
            # Past drafts come straight from the platform, not through the corpus checks.
            # One that can't be replayed is left out; it never stops the prediction. The
            # error text can hold ids, so only its type is logged.
            log.warning(
                "history: a %s draft could not be replayed (%s)", draft.season, type(exc).__name__
            )
            notes.append(f"{draft.season} draft left out: it could not be replayed")
            continue
        if not found:
            notes.append(f"{draft.season} draft: none of this draft's managers were in it")
            continue
        drafts_used += 1
        other_league_drafts += past.kind is not EvidenceKind.LEAGUE
        seasons.append(draft.season)
        for account, item in found.items():
            evidence.setdefault(account, []).append(item)

    leans: dict[str, Lean] = {}
    if (
        config.apart
        and isinstance(model, LogitMixture)
        and model.leans is not None
        and model.leans.active
        and leans_enabled()
    ):
        leans = build_leans(
            _recent_first(h.draft for h in history if h.kind is not EvidenceKind.LEAGUE),
            by_account,
            profiled,
            context.season,
        )
    priors, starts = _manager_starts(model, by_account, evidence, context.season, config, leans)
    managers = tuple(
        starts.get(m.platform_id, ManagerStart(manager_id=m.platform_id, matched=False))
        for m in teams
    )
    if not by_account:
        notes.append("no manager in this draft has a platform account we can match")
    return priors, report(
        _counted(notes),
        managers_matched=sum(m.matched for m in managers),
        drafts_used=drafts_used,
        other_league_drafts=other_league_drafts,
        seasons=tuple(sorted(set(seasons), reverse=True)),
        managers=managers,
    )
