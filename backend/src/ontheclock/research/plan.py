"""What a research run would do, and what it would cost, before anything is called.

One pass over a list of players, in three tiers:

1. **Gather**, once per player: a cheap model searches the web and writes a source
   pack. This is the only step that searches.
2. **Judge**, once per player and criterion: a model reads the pack and reports one
   finding. The team outlook is judged once per *team* from its players' packs, and
   filed under each of them.
3. **Escalate**, only when a judge of a criterion marked for it is unsure: a stronger
   model reads the same pack and the first finding, and its finding replaces it.

A plan lists the calls of the first two tiers that the cache does not already answer:
a source pack that is recent enough is not gathered again, and a finding judged from
the same pack with the same prompt version is not judged again. Escalations cannot be
listed ahead (nobody knows which judges will be unsure), so the estimate carries an
expected share of them and the ceiling carries all of them.

Two prices are given for a plan. **Expected** uses typical token counts and is a
guess until measured on a paid pilot. The **ceiling** is what the run could cost if
every call used all it is allowed and every call was retried and escalated; the run
itself can never pass its cap whatever these say (see
:mod:`ontheclock.research.costs`).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ontheclock.domain.enums import Position
from ontheclock.research.costs import ZERO, PriceList, Usage
from ontheclock.research.store import (
    CRITERION,
    MAX_MODEL_NAME,
    SEASON,
    TEAM,
    PlayerId,
    ResearchStore,
    SourcePack,
    StoredFinding,
    packs_digest,
)
from ontheclock.valuation.findings import Criterion

EFFECTS = frozenset({"points_pct", "games_expected", "spread_pct", "upside_pct"})


class ResearchPlayer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    player_id: PlayerId
    name: str = Field(min_length=1, max_length=120)
    position: Position
    team: str | None = Field(default=None, pattern=TEAM.pattern)
    drafted: int | None = Field(default=None, ge=1)
    """Where he is drafted among the players researched (1 is first), on the list of
    draft positions the run was planned from."""
    position_drafted: int | None = Field(default=None, ge=1)
    """The same among the players at his position."""
    projected_points: float | None = Field(default=None, ge=0, le=1000)
    """The season's fantasy points (PPR) the projections give him. With the two above
    it is what a judge's "consensus" is: a judge who cannot see it adjusts a number
    he has to imagine."""


class Tier(StrEnum):
    STRONG = "strong"
    LIGHT = "light"


@dataclass(frozen=True)
class CriterionSpec:
    criterion: str
    tier: Tier
    effects: frozenset[str]
    """The effects this criterion may report. Anything else a judge returns is dropped,
    so two criteria cannot both move the same number for the same reason (an injury
    acts through games, not through a cut to points as well)."""
    per_team: bool = False
    escalates: bool = False

    def __post_init__(self) -> None:
        if not CRITERION.fullmatch(self.criterion):
            raise ValueError(f"not a criterion name: {self.criterion!r}")
        if not self.effects or not self.effects <= EFFECTS:
            raise ValueError(f"effects must be some of {sorted(EFFECTS)}")
        if self.per_team and self.escalates:
            raise ValueError("a team criterion is not escalated")


DEFAULT_CRITERIA: tuple[CriterionSpec, ...] = (
    CriterionSpec(
        Criterion.USAGE_ROLE.value,
        Tier.STRONG,
        frozenset({"points_pct", "spread_pct"}),
        escalates=True,
    ),
    CriterionSpec(
        Criterion.INJURY_RISK.value,
        Tier.STRONG,
        frozenset({"games_expected", "spread_pct"}),
        escalates=True,
    ),
    CriterionSpec(
        Criterion.SCHEME_TEAM.value, Tier.STRONG, frozenset({"points_pct"}), per_team=True
    ),
    CriterionSpec(Criterion.EFFICIENCY_TALENT.value, Tier.STRONG, frozenset({"points_pct"})),
    CriterionSpec(Criterion.UPSIDE.value, Tier.STRONG, frozenset({"upside_pct"})),
    CriterionSpec(Criterion.AGE_ARC.value, Tier.LIGHT, frozenset({"points_pct", "spread_pct"})),
    CriterionSpec(Criterion.OFF_FIELD.value, Tier.LIGHT, frozenset({"games_expected"})),
)
"""The seven criteria of the design, the model tier that judges each, and what each
may move."""

RESEARCHED_POSITIONS = frozenset({Position.QB, Position.RB, Position.WR, Position.TE})

GATHER_LIMITS = Usage(input_tokens=400_000, output_tokens=24_000, searches=8)
JUDGE_LIMITS = Usage(input_tokens=40_000, output_tokens=6_000)
TEAM_LIMITS = Usage(input_tokens=150_000, output_tokens=6_000)
ESCALATE_LIMITS = Usage(input_tokens=45_000, output_tokens=12_000)
REVIEW_LIMITS = Usage(input_tokens=40_000, output_tokens=3_000)
"""The most one call of each kind may use. Output includes the model's own reasoning."""

GATHER_EXPECTED = Usage(input_tokens=105_000, output_tokens=12_000, searches=6)
JUDGE_EXPECTED = Usage(input_tokens=7_000, output_tokens=400)
TEAM_EXPECTED = Usage(input_tokens=16_000, output_tokens=500)
ESCALATE_EXPECTED = Usage(input_tokens=7_500, output_tokens=800)
REVIEW_EXPECTED = Usage(input_tokens=6_000, output_tokens=500)
"""Typical use, for the estimate, from the paid runs of December 2026 (the largest
ten players, 200 calls). Means measured there, in and out: gathering 94K and 11.4K
over 5.7 searches; a judge 6.0K and 335; a second opinion 6.5K and 750; a check 5.1K
and 440; a finding given again 6.65K and 400, which is priced as a judge's call. Ten
players are a thin measure, so these sit a little above what was seen. Gathering is
put just past the 100K step in the cheapest model's price on purpose, though its
mean was under it: four of the ten calls passed the step, and the count the cap is
held to should not assume that none will. A team's call
read 6.4K with one or two players' notes; the figure here allows for the four or
five players a team has on a full board, which has not been measured."""


@dataclass(frozen=True)
class ResearchSettings:
    season: str
    gather_model: str = "claude-haiku-5-5"
    strong_model: str = "claude-sonnet-5-5"
    light_model: str = "claude-haiku-5-5"
    escalate_model: str = "claude-opus-5-5"
    criteria: tuple[CriterionSpec, ...] = DEFAULT_CRITERIA
    positions: frozenset[Position] = RESEARCHED_POSITIONS

    gather_limits: Usage = GATHER_LIMITS
    judge_limits: Usage = JUDGE_LIMITS
    team_limits: Usage = TEAM_LIMITS
    escalate_limits: Usage = ESCALATE_LIMITS
    review_limits: Usage = REVIEW_LIMITS

    gather_expected: Usage = GATHER_EXPECTED
    judge_expected: Usage = JUDGE_EXPECTED
    team_expected: Usage = TEAM_EXPECTED
    escalate_expected: Usage = ESCALATE_EXPECTED
    review_expected: Usage = REVIEW_EXPECTED

    escalate_below: float = 0.5
    """A judge of an escalating criterion less confident than this is escalated."""
    expected_escalations: float = 0.27
    """The share of judges of an escalating criterion expected to be unsure. Measured
    at 25% and 30% on the two ten-player runs of December 2026."""
    review: bool = True
    """Have the light model check every player finding's summary against the notes,
    and have the judge give the finding again when the checker objects."""
    expected_revisions: float = 0.5
    """The share of checked findings expected to be given again. A guess, and a
    cautious one: the first checker objected to 87% and 77% of findings on the
    ten-player runs, mostly to facts the judge had been given and it had not; with
    those shown to it and minor faults set aside, the share has not been measured.
    A reading of those runs found a real misread in about one finding in ten."""
    pack_max_age_days: int = 7
    gather_version: str = "5"
    """Changes when the gathering prompt does; older packs are then gathered again."""
    judge_version: str = "5"
    """Changes when a judging prompt does; findings are then judged again, from the
    same packs."""
    max_attempts: int = 2
    """Calls per step: one retry when a reply cannot be used."""
    max_failed_steps: int = 5
    """The run stops when this many steps have failed. A broken prompt or a provider
    outage must not be paid for 800 times."""
    concurrency: int = 4
    call_timeout_seconds: float = 600.0
    min_pack_chars: int = 400

    def __post_init__(self) -> None:
        # In this order, so a setting that breaks several rules is told the same one.
        self._check_season_and_criteria()
        self._check_numbers()
        self._check_names()
        self._check_usage()

    def _check_season_and_criteria(self) -> None:
        if not SEASON.fullmatch(self.season):
            raise ValueError("season must be a year, such as 2027")
        names = [spec.criterion for spec in self.criteria]
        if not names or len(set(names)) != len(names):
            raise ValueError("criteria must be listed once each")

    def _check_numbers(self) -> None:
        shares = (self.escalate_below, self.expected_escalations, self.expected_revisions)
        if not all(0 <= share <= 1 for share in shares):
            raise ValueError(
                "escalate_below, expected_escalations and expected_revisions are shares, 0 to 1"
            )
        if self.pack_max_age_days < 0:
            raise ValueError("pack_max_age_days must be >= 0")
        if self.max_attempts < 1 or self.max_failed_steps < 1 or self.concurrency < 1:
            raise ValueError("max_attempts, max_failed_steps and concurrency must be >= 1")
        if not 0 < self.call_timeout_seconds <= 3600:
            raise ValueError("call_timeout_seconds must be between 0 and 3600")
        if self.min_pack_chars < 1:
            raise ValueError("min_pack_chars must be >= 1")

    def _check_names(self) -> None:
        for name in ("gather_version", "judge_version"):
            if not 1 <= len(getattr(self, name)) <= 40:
                raise ValueError(f"{name} must be 1 to 40 characters")
        # A name the cache cannot file would be found out only after the call was paid for.
        for name in ("gather_model", "strong_model", "light_model", "escalate_model"):
            if not 1 <= len(getattr(self, name)) <= MAX_MODEL_NAME:
                raise ValueError(f"{name} must be 1 to {MAX_MODEL_NAME} characters")

    def _check_usage(self) -> None:
        for kind in ("gather", "judge", "team", "escalate", "review"):
            limits: Usage = getattr(self, f"{kind}_limits")
            expected: Usage = getattr(self, f"{kind}_expected")
            if limits.input_tokens < 1 or limits.output_tokens < 1:
                raise ValueError(f"{kind}_limits must allow some input and some output")
            if not expected.within(limits):
                raise ValueError(f"{kind}_expected is above {kind}_limits")
        if self.gather_limits.searches < 1:
            raise ValueError("gathering needs at least one search")

    def spec(self, criterion: str) -> CriterionSpec:
        for spec in self.criteria:
            if spec.criterion == criterion:
                return spec
        raise KeyError(criterion)

    def judge_model(self, spec: CriterionSpec) -> str:
        return self.strong_model if spec.tier is Tier.STRONG else self.light_model

    def wants_escalation(self, spec: CriterionSpec, stored: StoredFinding) -> bool:
        """Whether a stored finding is a first judge's unsure answer that no stronger
        model has looked at yet (the run that judged it stopped first)."""
        return (
            spec.escalates
            and not stored.escalated
            and stored.finding.confidence < self.escalate_below
        )

    def wants_review(self, stored: StoredFinding) -> bool:
        """Whether a stored finding still has to be read by the checker: the run that
        judged it stopped first or was made with checking off, or the checker objected
        and the corrected finding never came (so each later run tries once more)."""
        return self.review and (not stored.reviewed or stored.disputed)

    def pack_is_fresh(self, pack: SourcePack | None, today: date) -> bool:
        if pack is None or pack.prompt_version != self.gather_version:
            return False
        # A pack may be stamped a day "after" today: stamps are UTC while ``today`` can
        # be a local date, and a run can cross midnight. That is not a stale pack.
        age = (today - pack.gathered_at.date()).days
        return -1 <= age <= self.pack_max_age_days


class StepKind(StrEnum):
    GATHER = "gather"
    TEAM = "team"
    JUDGE = "judge"
    ESCALATE = "escalate"
    REVIEW = "review"
    REVISE = "revise"


@dataclass(frozen=True)
class Step:
    kind: StepKind
    key: str
    """Unique in a plan: ``judge/sleeper:4046/usage_role``."""
    model: str
    limits: Usage
    expected: Usage
    player: ResearchPlayer | None = None
    team: str | None = None
    criterion: str | None = None
    check_only: bool = False
    """A judge step whose finding is already stored and only has to be checked: the
    run makes no judge call for it, so the estimate expects none."""


def gather_step(player: ResearchPlayer, settings: ResearchSettings) -> Step:
    return Step(
        StepKind.GATHER,
        f"gather/{player.player_id}",
        settings.gather_model,
        settings.gather_limits,
        settings.gather_expected,
        player=player,
    )


def judge_step(
    player: ResearchPlayer,
    spec: CriterionSpec,
    settings: ResearchSettings,
    *,
    check_only: bool = False,
) -> Step:
    return Step(
        StepKind.JUDGE,
        f"judge/{player.player_id}/{spec.criterion}",
        settings.judge_model(spec),
        settings.judge_limits,
        settings.judge_expected,
        player=player,
        criterion=spec.criterion,
        check_only=check_only,
    )


def team_step(team: str, spec: CriterionSpec, settings: ResearchSettings) -> Step:
    return Step(
        StepKind.TEAM,
        f"team/{team}/{spec.criterion}",
        settings.judge_model(spec),
        settings.team_limits,
        settings.team_expected,
        team=team,
        criterion=spec.criterion,
    )


def escalate_step(player: ResearchPlayer, spec: CriterionSpec, settings: ResearchSettings) -> Step:
    return Step(
        StepKind.ESCALATE,
        f"escalate/{player.player_id}/{spec.criterion}",
        settings.escalate_model,
        settings.escalate_limits,
        settings.escalate_expected,
        player=player,
        criterion=spec.criterion,
    )


def review_step(player: ResearchPlayer, spec: CriterionSpec, settings: ResearchSettings) -> Step:
    return Step(
        StepKind.REVIEW,
        f"review/{player.player_id}/{spec.criterion}",
        settings.light_model,
        settings.review_limits,
        settings.review_expected,
        player=player,
        criterion=spec.criterion,
    )


def revise_step(
    player: ResearchPlayer, spec: CriterionSpec, settings: ResearchSettings, *, escalated: bool
) -> Step:
    """The finding given again by whoever gave it: the judge, or the stronger model
    if it was escalated (a second opinion is not handed back down)."""
    return Step(
        StepKind.REVISE,
        f"revise/{player.player_id}/{spec.criterion}",
        settings.escalate_model if escalated else settings.judge_model(spec),
        settings.escalate_limits if escalated else settings.judge_limits,
        settings.escalate_expected if escalated else settings.judge_expected,
        player=player,
        criterion=spec.criterion,
    )


@dataclass(frozen=True)
class Plan:
    season: str
    players: tuple[ResearchPlayer, ...]
    """The players researched, best first."""
    steps: tuple[Step, ...]
    """Gathering first, then teams, then players' judges; each group best player
    first."""
    left_out: Mapping[str, int] = field(default_factory=dict)
    """Players given but not researched, by reason."""
    packs_reused: int = 0
    findings_reused: int = 0

    def of(self, kind: StepKind) -> tuple[Step, ...]:
        return tuple(step for step in self.steps if step.kind is kind)

    def members(self, team: str) -> tuple[ResearchPlayer, ...]:
        return tuple(player for player in self.players if player.team == team)


def build_plan(
    players: Sequence[ResearchPlayer],
    store: ResearchStore,
    settings: ResearchSettings,
    today: date,
) -> Plan:
    """The calls a run over ``players`` (best first) needs, given what is cached."""
    left_out: Counter[str] = Counter()
    chosen: dict[str, ResearchPlayer] = {}
    for player in players:
        if player.position not in settings.positions:
            left_out[f"{player.position.value} is not researched"] += 1
        elif player.player_id in chosen:
            left_out["listed twice"] += 1
        else:
            chosen[player.player_id] = player
    researched = tuple(chosen.values())

    packs: dict[str, SourcePack] = {}
    gathers: list[Step] = []
    for player in researched:
        pack = store.pack(settings.season, player.player_id)
        if pack is not None and settings.pack_is_fresh(pack, today):
            packs[player.player_id] = pack
        else:
            gathers.append(gather_step(player, settings))

    reused = 0
    teams: list[Step] = []
    judges: list[Step] = []
    team_specs = [spec for spec in settings.criteria if spec.per_team]
    player_specs = [spec for spec in settings.criteria if not spec.per_team]
    seen_teams: dict[str, None] = {}
    for player in researched:
        if player.team is not None:
            seen_teams.setdefault(player.team)
    for team in seen_teams:
        members = [player for player in researched if player.team == team]
        have = [packs[m.player_id] for m in members if m.player_id in packs]
        digest = packs_digest(have) if len(have) == len(members) else None
        for spec in team_specs:
            filed = [
                store.finding(settings.season, member.player_id, spec.criterion)
                for member in members
            ]
            fresh = digest is not None and all(
                one is not None and one.fresh_for(digest, settings.judge_version) for one in filed
            )
            if fresh:
                reused += len(members)
            else:
                teams.append(team_step(team, spec, settings))
    if team_specs:
        left_out["no team, so no team outlook"] += sum(p.team is None for p in researched)
    for player in researched:
        player_pack = packs.get(player.player_id)
        for spec in player_specs:
            stored = (
                store.finding(settings.season, player.player_id, spec.criterion)
                if player_pack is not None
                else None
            )
            kept = (
                stored is not None
                and player_pack is not None
                and stored.fresh_for(player_pack.digest, settings.judge_version)
                and not settings.wants_escalation(spec, stored)
            )
            if kept and stored is not None and not settings.wants_review(stored):
                reused += 1
            else:
                judges.append(judge_step(player, spec, settings, check_only=kept))
    return Plan(
        season=settings.season,
        players=researched,
        steps=(*gathers, *teams, *judges),
        left_out={reason: count for reason, count in left_out.items() if count},
        packs_reused=len(packs),
        findings_reused=reused,
    )


@dataclass(frozen=True)
class CostEstimate:
    expected: Decimal
    ceiling: Decimal
    calls: Mapping[str, int]
    """Planned calls by kind (escalations are not planned; see ``escalations``)."""
    expected_by_kind: Mapping[str, Decimal]
    escalations: tuple[float, int]
    """Escalations expected, and the most there can be."""
    searches: tuple[int, int]
    """Web searches expected, and the most there can be."""
    reviews: int = 0
    """Findings a checker will read: one per planned player judge, when checking is on."""
    checks_only: int = 0
    """Stored findings among ``reviews`` that only have to be checked: no judge call
    is expected for them, though the ceiling allows for one."""
    revisions: float = 0.0
    """Findings expected to be given again after objections (at most ``reviews``)."""
    likely: Decimal = ZERO
    """What the provider is likely to bill for the expected use. At most
    ``expected``, which reads a searching call's summed input the dearest way (see
    :meth:`~ontheclock.research.costs.PriceList.likely_cost`)."""
    largest_call: Decimal = ZERO
    """The ceiling of the dearest single call the run can make. A run needs this much
    room under its cap to make its last call."""


def estimate(plan: Plan, prices: PriceList, settings: ResearchSettings) -> CostEstimate:
    """Raises :class:`~ontheclock.research.costs.UnknownModelError` if the plan uses a
    model the price list does not price."""
    calls: Counter[str] = Counter()
    by_kind: dict[str, Decimal] = {}
    expected = ceiling = largest = ZERO
    searches = most_searches = 0
    can_escalate = may_escalate = 0
    saved = ZERO
    reviews = checks_only = 0
    revision_share = Decimal(str(settings.expected_revisions))
    for step in plan.steps:
        if step.check_only:
            # No judge call is expected, only the check below. The ceiling keeps the
            # call all the same: a file that changes under the run is judged again.
            checks_only += 1
        else:
            calls[step.kind.value] += 1
            cost = prices.cost(step.model, step.expected)
            by_kind[step.kind.value] = by_kind.get(step.kind.value, ZERO) + cost
            expected += cost
            saved += cost - prices.likely_cost(step.model, step.expected)
        most = prices.ceiling(step.model, step.limits)
        largest = max(largest, most)
        ceiling += most * settings.max_attempts
        searches += step.expected.searches
        most_searches += step.limits.searches * settings.max_attempts
        if step.kind is StepKind.JUDGE and step.criterion is not None and step.player:
            spec = settings.spec(step.criterion)
            may_escalate += spec.escalates
            can_escalate += spec.escalates and not step.check_only
            if settings.review:
                # Neither is a planned call: whether a finding is objected to, and by
                # which model it is then given again, is known only when it happens.
                reviews += 1
                check = review_step(step.player, spec, settings)
                again = revise_step(step.player, spec, settings, escalated=False)
                dearest = revise_step(step.player, spec, settings, escalated=spec.escalates)
                checked = prices.cost(check.model, check.expected)
                revised = prices.cost(again.model, again.expected) * revision_share
                for kind, amount in ((StepKind.REVIEW, checked), (StepKind.REVISE, revised)):
                    by_kind[kind.value] = by_kind.get(kind.value, ZERO) + amount
                expected += checked + revised
                for extra in (check, dearest):
                    most = prices.ceiling(extra.model, extra.limits)
                    largest = max(largest, most)
                    ceiling += most * settings.max_attempts
    share = Decimal(str(settings.expected_escalations))
    one = prices.cost(settings.escalate_model, settings.escalate_expected)
    escalated = one * can_escalate * share
    if may_escalate:
        by_kind[StepKind.ESCALATE.value] = escalated
    expected += escalated
    most_escalation = prices.ceiling(settings.escalate_model, settings.escalate_limits)
    ceiling += most_escalation * may_escalate * settings.max_attempts
    if may_escalate:
        largest = max(largest, most_escalation)
    return CostEstimate(
        expected=expected,
        ceiling=ceiling,
        calls=dict(calls),
        expected_by_kind=by_kind,
        escalations=(can_escalate * settings.expected_escalations, may_escalate),
        searches=(searches, most_searches),
        largest_call=largest,
        reviews=reviews,
        checks_only=checks_only,
        revisions=reviews * settings.expected_revisions,
        likely=expected - saved,
    )


__all__ = [
    "DEFAULT_CRITERIA",
    "EFFECTS",
    "CostEstimate",
    "CriterionSpec",
    "Plan",
    "ResearchPlayer",
    "ResearchSettings",
    "Step",
    "StepKind",
    "Tier",
    "build_plan",
    "escalate_step",
    "estimate",
    "gather_step",
    "judge_step",
    "review_step",
    "revise_step",
    "team_step",
]
