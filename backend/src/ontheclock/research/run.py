"""Carry out a research plan under a hard cap.

``run_research`` works through a :class:`~ontheclock.research.plan.Plan` in three
phases: gather every source pack, judge the teams, judge the players (each judge
followed at once by its escalation, if it was unsure). Within a phase a few calls run
side by side.

**It stops rather than overspend.** Before any call:

* The plan is priced. A model without a price stops the run before it starts, and so
  does a cap below the expected cost (unless a partial run was asked for): half a
  pass that was never going to fit is money for nothing.
* Each call reserves its ceiling on the ledger. A call that does not fit waits for
  the calls that are out to come back (they hold their ceilings, and mostly cost
  less). If it still does not fit with nothing out, the run ends: nothing new starts.
  So a run needs room for one whole call at its end, and a cap right at the expected
  cost can stop a few calls short.

And it stops for trouble that would otherwise be paid for again and again:

* ``max_failed_steps`` steps that failed (a broken prompt, an outage),
* a reply that used more than its call's limits (the limits are what the cap rests
  on, so the run does not go on as if they held),
* an error this code does not know. The call it happened in is charged its whole
  reservation, since nobody knows what the provider billed.

A step is retried once when its reply cannot be used; each try is a call, reserved
and paid like any other. A step whose answer is already cached costs nothing: that
is checked again here, against the source pack as it now is, so a run repeated after
a full one makes no calls at all.

Every run leaves a report in the store, also when it ends by an error or is
cancelled: what each step did, what was spent and why it stopped.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, ValidationError

from ontheclock.research.client import (
    ModelCallError,
    ModelClient,
    ModelReply,
    ModelRequest,
    ParsedFinding,
    Prompt,
    PromptBook,
    ReplyError,
    parse_finding,
    parse_review,
)
from ontheclock.research.costs import (
    ZERO,
    BudgetExceededError,
    Ledger,
    PriceList,
    Reservation,
    Usage,
    dollars,
)
from ontheclock.research.plan import (
    CriterionSpec,
    Plan,
    ResearchPlayer,
    ResearchSettings,
    Step,
    StepKind,
    escalate_step,
    estimate,
    review_step,
    revise_step,
)
from ontheclock.research.store import (
    MAX_PACK_CHARS,
    ResearchStore,
    SourcePack,
    StoredFinding,
    packs_digest,
    team_subject,
    unique_links,
)
from ontheclock.sessions.tasks import stop_tasks

log = logging.getLogger(__name__)


class Outcome(StrEnum):
    DONE = "done"
    CACHED = "cached"
    FAILED = "failed"
    NOT_STARTED = "not_started"


class StopReason(StrEnum):
    COMPLETED = "completed"
    BUDGET = "budget"
    FAILURES = "failures"
    OVER_LIMITS = "over_limits"
    ERROR = "error"
    CANCELLED = "cancelled"


NO_USAGE = Usage()


class StepRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    kind: StepKind
    model: str
    outcome: Outcome
    calls: int = 0
    cost: Decimal = ZERO
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0
    """What the step's calls used, as far as they said (a call of unknown cost adds
    nothing here). These are what the plan's guesses are corrected from."""
    note: str = ""


class RunReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str
    season: str
    started_at: datetime
    finished_at: datetime
    stop_reason: StopReason
    cap: Decimal
    spent: Decimal
    likely_spent: Decimal | None = None
    """What the provider most likely billed, when that is less than ``spent``: the
    cap is held against ``spent``, which reads a searching call's summed input the
    dearest way. An estimate; the provider's usage page is the bill."""
    expected: Decimal
    """What the plan was expected to cost when the run began."""
    prices_as_of: date
    calls: int
    calls_of_unknown_cost: int
    """Calls charged their whole reservation because no usage came back."""
    searches: int
    by_model: dict[str, Decimal]
    escalations: int
    reviews: int = 0
    """Findings a checker read against their notes."""
    objected: int = 0
    """Of those, the findings it objected to seriously (and that were to be given
    again)."""
    minor_only: int = 0
    """Findings with minor objections alone: kept as they are."""
    revisions: int = 0
    """Of those, the findings their judge then gave again."""
    conceded: int = 0
    """Checker entries left out because they said the statement was supported."""
    packs_cut: int = 0
    """Notes gathered in this run that stop early: the reply ran into its limit."""
    evidence_dropped: int
    """Links judges cited that were not in their source pack."""
    effects_dropped: int
    """Effects judges reported that their criterion may not move."""
    steps: tuple[StepRecord, ...]

    def count(self, outcome: Outcome) -> int:
        return sum(step.outcome is outcome for step in self.steps)

    def summary(self) -> str:
        lines = [
            f"run {self.run_id}, season {self.season}: {self.stop_reason.value}",
            f"spent {dollars(self.spent)} of a {dollars(self.cap)} cap "
            f"(expected {dollars(self.expected)}) in {self.calls} calls, "
            f"{self.searches} searches",
            f"steps: {self.count(Outcome.DONE)} done, {self.count(Outcome.CACHED)} already "
            f"cached, {self.count(Outcome.FAILED)} failed, "
            f"{self.count(Outcome.NOT_STARTED)} not started; {self.escalations} escalated",
        ]
        if self.likely_spent is not None and self.likely_spent < self.spent:
            lines.insert(
                2,
                f"the provider's bill is likely nearer {dollars(self.likely_spent)}: the "
                "figure above counts calls that searched at the dearest rate they could "
                "have been billed",
            )
        if self.reviews:
            lines.append(
                f"checked against their notes: {self.reviews} findings, {self.objected} "
                f"objected to, {self.revisions} given again"
                + (f", {self.minor_only} with minor faults only" if self.minor_only else "")
            )
            if self.conceded:
                lines.append(
                    f"  the checker listed {self.conceded} statements it found supported; "
                    "they were not counted as objections"
                )
        for model, amount in sorted(self.by_model.items()):
            lines.append(f"  {model}: {dollars(amount)}")
        for kind in StepKind:
            called = [step for step in self.steps if step.kind is kind and step.calls]
            if called:
                most = max(step.input_tokens for step in called)
                lines.append(
                    f"  {kind.value}: {len(called)} steps, "
                    f"{sum(step.input_tokens for step in called):,} tokens in (the largest "
                    f"step {most:,}), {sum(step.output_tokens for step in called):,} out, "
                    f"{sum(step.searches for step in called)} searches"
                )
        if self.calls_of_unknown_cost:
            lines.append(
                f"{self.calls_of_unknown_cost} calls gave no usage and were charged the most "
                "they could have cost"
            )
        if self.packs_cut:
            lines.append(
                f"notes cut short at the output limit: {self.packs_cut} players (kept and "
                "judged; their last sections may be missing)"
            )
        if self.evidence_dropped or self.effects_dropped:
            lines.append(
                f"removed from findings: {self.evidence_dropped} links that were not in the "
                f"source pack, {self.effects_dropped} effects the criterion may not move"
            )
        for step in self.steps:
            if step.outcome is Outcome.FAILED:
                lines.append(f"  failed {step.key}: {step.note}")
        return "\n".join(lines)


class BudgetTooSmallError(Exception):
    """The cap is below what the plan is expected to cost. Nothing was called."""


def _now() -> datetime:
    return datetime.now(UTC)


async def run_research(
    plan: Plan,
    *,
    client: ModelClient,
    prompts: PromptBook,
    store: ResearchStore,
    settings: ResearchSettings,
    prices: PriceList,
    cap: Decimal,
    today: date,
    clock: Callable[[], datetime] = _now,
    allow_partial: bool = False,
    run_id: str | None = None,
) -> RunReport:
    """Run the plan. Spends at most ``cap`` as long as calls keep to their limits.

    Raises :class:`BudgetTooSmallError` (before any call) when the cap is under the
    expected cost and ``allow_partial`` is not set, and
    :class:`~ontheclock.research.costs.UnknownModelError` (before any call) for a
    model without a price.
    """
    if plan.season != settings.season:
        raise ValueError("the plan is for a different season than the settings")
    expected = estimate(plan, prices, settings).expected
    if expected > cap and not allow_partial:
        raise BudgetTooSmallError(
            f"this run is expected to cost {dollars(expected)}, over the {dollars(cap)} cap"
        )
    run = _Run(plan, client, prompts, store, settings, prices, Ledger(cap), today, clock)
    started = clock()
    name = run_id or started.strftime("%Y%m%dT%H%M%S_%fZ")
    try:
        await run.phase(plan.of(StepKind.GATHER), run.gather)
        await run.phase(plan.of(StepKind.TEAM), run.team)
        await run.phase(plan.of(StepKind.JUDGE), run.judge)
    except asyncio.CancelledError:
        run.stop_for(StopReason.CANCELLED)
        raise
    except Exception:
        run.stop_for(StopReason.ERROR)
        raise
    finally:
        report = run.report(name, started, clock(), expected)
        try:
            store.save_run(name, report.model_dump(mode="json"))
        except OSError:
            log.exception("the report of research run %s could not be saved", name)
        log.info("research %s", report.summary().replace("\n", "; "))
    return report


class _Run:
    def __init__(
        self,
        plan: Plan,
        client: ModelClient,
        prompts: PromptBook,
        store: ResearchStore,
        settings: ResearchSettings,
        prices: PriceList,
        ledger: Ledger,
        today: date,
        clock: Callable[[], datetime],
    ) -> None:
        self.plan = plan
        self.client = client
        self.prompts = prompts
        self.store = store
        self.settings = settings
        self.prices = prices
        self.ledger = ledger
        self.today = today
        self.clock = clock
        self.stopped: StopReason | None = None
        self.records: dict[str, StepRecord] = {}
        self.calls = 0
        self.unknown = 0
        self.searches = 0
        self.failed = 0
        self.escalations = 0
        self.saved = ZERO
        """How much less the provider likely billed than the ledger counted."""
        self.reviews = 0
        self.objected = 0
        self.minor_only = 0
        self.revisions = 0
        self.conceded = 0
        self.packs_cut = 0
        self.evidence_dropped = 0
        self.effects_dropped = 0
        self.by_model: dict[str, Decimal] = {}
        self.money_back = asyncio.Event()
        """Set whenever a call is settled, for calls waiting for room under the cap."""

    # ----------------------------------------------------------------- control

    def stop_for(self, reason: StopReason) -> None:
        """The first reason to stop is the one reported."""
        if self.stopped is None:
            self.stopped = reason

    async def phase(self, steps: Sequence[Step], handle: Callable[[Step], Awaitable[None]]) -> None:
        """Work through ``steps`` in order, a few at a time. A step reached after the
        run has stopped is not started."""
        waiting = deque(steps)

        async def worker() -> None:
            while waiting:
                step = waiting.popleft()
                if self.stopped is None:
                    await handle(step)

        workers = [
            asyncio.create_task(worker(), name=f"research-{number}")
            for number in range(min(self.settings.concurrency, len(steps)))
        ]
        if not workers:
            return
        try:
            await asyncio.wait(workers, return_when=asyncio.FIRST_EXCEPTION)
        finally:
            # Still running here means one of them failed, or this run was cancelled.
            await stop_tasks(*(task for task in workers if not task.done()))
        for task in workers:
            error = None if task.cancelled() else task.exception()
            if error is not None:
                raise error

    def record(
        self,
        step: Step,
        outcome: Outcome,
        *,
        calls: int = 0,
        cost: Decimal = ZERO,
        used: Usage = NO_USAGE,
        note: str = "",
    ) -> None:
        self.records[step.key] = StepRecord(
            key=step.key,
            kind=step.kind,
            model=step.model,
            outcome=outcome,
            calls=calls,
            cost=cost,
            input_tokens=used.input_tokens,
            output_tokens=used.output_tokens,
            searches=used.searches,
            note=note[:500],
        )

    def report(
        self, run_id: str, started: datetime, finished: datetime, expected: Decimal
    ) -> RunReport:
        steps: list[StepRecord] = []
        for step in self.plan.steps:
            steps.append(
                self.records.get(step.key)
                or StepRecord(
                    key=step.key, kind=step.kind, model=step.model, outcome=Outcome.NOT_STARTED
                )
            )
            if step.kind is StepKind.JUDGE:
                for later in ("escalate", "review", "revise"):
                    followed = self.records.get(step.key.replace("judge/", f"{later}/", 1))
                    if followed is not None:
                        steps.append(followed)
        return RunReport(
            run_id=run_id,
            season=self.plan.season,
            started_at=started,
            finished_at=finished,
            stop_reason=self.stopped or StopReason.COMPLETED,
            cap=self.ledger.cap,
            spent=self.ledger.spent,
            likely_spent=self.ledger.spent - self.saved if self.saved else None,
            expected=expected,
            prices_as_of=self.prices.as_of,
            calls=self.calls,
            calls_of_unknown_cost=self.unknown,
            searches=self.searches,
            by_model=dict(self.by_model),
            escalations=self.escalations,
            reviews=self.reviews,
            objected=self.objected,
            minor_only=self.minor_only,
            revisions=self.revisions,
            conceded=self.conceded,
            packs_cut=self.packs_cut,
            evidence_dropped=self.evidence_dropped,
            effects_dropped=self.effects_dropped,
            steps=tuple(steps),
        )

    # ------------------------------------------------------------------- calls

    def _settle(self, step: Step, reservation: Reservation, usage: Usage | None) -> Decimal:
        """Charge a finished call; returns what it was charged."""
        before = self.ledger.spent
        try:
            actual = None if usage is None else self.prices.cost(step.model, usage)
            self.ledger.settle(reservation, actual)
        finally:
            # Whatever happened, calls waiting for room must look again, not wait forever.
            self.money_back.set()
        charged = self.ledger.spent - before
        self.by_model[step.model] = self.by_model.get(step.model, ZERO) + charged
        self.saved += (
            ZERO
            if usage is None
            else charged - min(charged, self.prices.likely_cost(step.model, usage))
        )
        if usage is None:
            self.unknown += 1
        else:
            self.searches += usage.searches
            if not usage.within(step.limits):
                log.error(
                    "%s used more than its limits: %s against %s", step.key, usage, step.limits
                )
                self.stop_for(StopReason.OVER_LIMITS)
        return charged

    async def _reserve(self, step: Step, notes: list[str]) -> Reservation | None:
        """Set aside the most one call of the step can cost. ``None`` when the run
        stopped, or the budget has no room for it (the run is then stopped and the reason
        added to ``notes``)."""
        while True:
            try:
                return self.ledger.reserve(self.prices.ceiling(step.model, step.limits), step.key)
            except BudgetExceededError as error:
                if self.ledger.reserved > 0:
                    # Calls that are out hold more than they will cost. Ask again when
                    # one of them is back (each is bounded by the call timeout).
                    self.money_back.clear()
                    await self.money_back.wait()
                    if self.stopped is not None:
                        return None
                    continue
                notes.append(str(error))
                self.stop_for(StopReason.BUDGET)
                return None

    async def call[T](
        self, step: Step, prompt: Prompt, accept: Callable[[ModelReply], T]
    ) -> T | None:
        """Make the step's call, once more if the reply cannot be used, and record the
        step. ``accept`` turns a reply into the step's result and stores it, or raises
        :class:`ReplyError`. Returns ``None`` when the step produced nothing."""
        notes: list[str] = []
        cost = ZERO
        used = NO_USAGE
        calls = 0
        request = ModelRequest(step.kind, step.model, prompt, step.limits)
        while calls < self.settings.max_attempts and self.stopped is None:
            reservation = await self._reserve(step, notes)
            if reservation is None:
                break
            calls += 1
            self.calls += 1
            try:
                async with asyncio.timeout(self.settings.call_timeout_seconds):
                    reply = await self.client.complete(request)
            except ModelCallError as error:
                cost += self._settle(step, reservation, error.usage)
                used = used + (error.usage or NO_USAGE)
                notes.append(f"the call failed: {error}")
                if not error.retry:
                    break
                continue
            except TimeoutError:
                cost += self._settle(step, reservation, None)
                notes.append("no reply in time")
                continue
            except BaseException:
                # Cancelled, or an error nobody planned for: what it cost is unknown.
                self._settle(step, reservation, None)
                raise
            cost += self._settle(step, reservation, reply.usage)
            used = used + reply.usage
            try:
                result = accept(reply)
            except ReplyError as error:
                notes.append(str(error))
                continue
            self.record(
                step, Outcome.DONE, calls=calls, cost=cost, used=used, note="; ".join(notes)
            )
            return result
        if calls:
            self.record(
                step, Outcome.FAILED, calls=calls, cost=cost, used=used, note="; ".join(notes)
            )
            self.failed += 1
            if self.failed >= self.settings.max_failed_steps:
                self.stop_for(StopReason.FAILURES)
        else:
            self.record(step, Outcome.NOT_STARTED, note="; ".join(notes))
        return None

    # ------------------------------------------------------------------- steps

    def _pack(self, player_id: str) -> SourcePack | None:
        pack = self.store.pack(self.plan.season, player_id)
        # Against the date the run began, like the plan: a pack the plan counted as
        # current stays current for the whole run, and one this run gathers after
        # midnight is dated a day ahead, which ``pack_is_fresh`` allows.
        return pack if self.settings.pack_is_fresh(pack, self.today) else None

    async def gather(self, step: Step) -> None:
        player = step.player
        if player is None:
            raise ValueError(f"{step.key} names no player")
        if self._pack(player.player_id) is not None:
            self.record(step, Outcome.CACHED)
            return

        def accept(reply: ModelReply) -> SourcePack:
            text = reply.text.strip()
            if len(text) < self.settings.min_pack_chars:
                raise ReplyError("the reply is too short to be a source pack")
            sources = unique_links(reply.sources)
            if not sources:
                raise ReplyError("the reply names no pages it read")
            try:
                pack = SourcePack(
                    player_id=player.player_id,
                    name=player.name,
                    team=player.team,
                    season=self.plan.season,
                    text=text[:MAX_PACK_CHARS],
                    sources=sources,
                    gathered_at=self.clock(),
                    model=step.model,
                    prompt_version=self.settings.gather_version,
                    cut=not reply.complete or len(text) > MAX_PACK_CHARS,
                )
            except ValidationError:
                raise ReplyError("the reply does not make a source pack") from None
            self.store.save_pack(pack)
            self.packs_cut += pack.cut
            return pack

        await self.call(step, self.prompts.gather(player, self.plan.season, self.today), accept)

    def _stored(
        self, step: Step, parsed: ParsedFinding, digest: str, *, first: ParsedFinding | None = None
    ) -> StoredFinding:
        self.evidence_dropped += parsed.evidence_dropped
        self.effects_dropped += len(parsed.effects_dropped)
        return StoredFinding(
            finding=parsed.finding,
            model=step.model,
            judged_at=self.clock(),
            pack_digest=digest,
            prompt_version=self.settings.judge_version,
            escalated=first is not None,
            first_confidence=None if first is None else first.finding.confidence,
            evidence_dropped=parsed.evidence_dropped,
        )

    async def judge(self, step: Step) -> None:
        player = step.player
        if player is None or step.criterion is None:
            raise ValueError(f"{step.key} names no player or no criterion")
        spec = self.settings.spec(step.criterion)
        season = self.plan.season
        pack = self._pack(player.player_id)
        if pack is None:
            self.record(step, Outcome.NOT_STARTED, note="no source pack to judge from")
            return
        stored = self.store.finding(season, player.player_id, spec.criterion)
        first: ParsedFinding | None
        if stored is not None and stored.fresh_for(pack.digest, self.settings.judge_version):
            self.record(step, Outcome.CACHED)
            # Judged on an earlier run that stopped before it could be escalated, or
            # before a checker had read it.
            first = ParsedFinding(stored.finding, evidence_dropped=0, effects_dropped=())
            if not self.settings.wants_escalation(spec, stored):
                if self.settings.wants_review(stored):
                    await self.review(player, spec, pack, first, escalated=stored.escalated)
                return
        else:

            def accept(reply: ModelReply) -> ParsedFinding:
                parsed = parse_finding(
                    reply,
                    subject=player.player_id,
                    spec=spec,
                    as_of=self.today,
                    sources=pack.sources,
                )
                self.store.save_finding(season, self._stored(step, parsed, pack.digest))
                return parsed

            first = await self.call(
                step, self.prompts.judge(spec, player, pack, self.today), accept
            )
        unsure = (
            first is not None
            and spec.escalates
            and first.finding.confidence < self.settings.escalate_below
        )
        if first is None or self.stopped is not None:
            return
        if not unsure:
            await self.review(player, spec, pack, first, escalated=False)
            return
        again = escalate_step(player, spec, self.settings)

        def accept_second(reply: ModelReply) -> ParsedFinding:
            parsed = parse_finding(
                reply, subject=player.player_id, spec=spec, as_of=self.today, sources=pack.sources
            )
            self.store.save_finding(season, self._stored(again, parsed, pack.digest, first=first))
            return parsed

        prompt = self.prompts.escalate(spec, player, pack, first.finding, self.today)
        second = await self.call(again, prompt, accept_second)
        if second is not None:
            self.escalations += 1
        # A second opinion that failed leaves the first finding standing, and the next
        # run asks for the second again: it is checked then, not now.
        if second is not None and self.stopped is None:
            await self.review(player, spec, pack, second, escalated=True)

    async def review(
        self,
        player: ResearchPlayer,
        spec: CriterionSpec,
        pack: SourcePack,
        given: ParsedFinding,
        *,
        escalated: bool,
    ) -> None:
        """Have a checker read the finding's summary against the notes and, if it
        objects, have whoever gave the finding give it again, once. The second
        answer is not checked again: one round is what a finding is worth, and it
        cannot go on for ever."""
        if not self.settings.review:
            return
        season = self.plan.season
        check = review_step(player, spec, self.settings)
        prompt = self.prompts.review(player, pack, given.finding, self.today)
        said = await self.call(check, prompt, parse_review)
        filed = self.store.finding(season, player.player_id, spec.criterion)
        if said is None or filed is None or filed.finding != given.finding:
            return  # the check failed (the next run tries again), or the file changed
        self.reviews += 1
        self.conceded += len(said.conceded)
        objections = said.serious
        marks = {
            "reviewed": True,
            "objections": len(objections),
            "minor_objections": len(said.minor),
            "objection_notes": said.notes,
            "conceded_notes": said.conceded,
        }
        checked = filed.model_copy(update=marks)
        # Filed before the second try: if that fails, the finding stands as the one
        # objected to, and says so.
        self.store.save_finding(season, checked)
        if said.minor and not objections:
            self.minor_only += 1
        # Only a serious objection has the finding given again: the second answer
        # costs as much as the first, and a source named loosely is not worth it.
        if not objections or self.stopped is not None:
            return
        self.objected += 1
        again = revise_step(player, spec, self.settings, escalated=escalated)

        def accept(reply: ModelReply) -> ParsedFinding:
            parsed = parse_finding(
                reply, subject=player.player_id, spec=spec, as_of=self.today, sources=pack.sources
            )
            fresh = self._stored(again, parsed, pack.digest)
            kept = {
                **marks,
                "escalated": checked.escalated,
                "first_confidence": checked.first_confidence,
                "revised": True,
                "before_revision": given.finding,
            }
            self.store.save_finding(season, fresh.model_copy(update=kept))
            return parsed

        prompt = self.prompts.revise(spec, player, pack, given.finding, objections, self.today)
        if await self.call(again, prompt, accept) is not None:
            self.revisions += 1

    async def team(self, step: Step) -> None:
        team = step.team
        if team is None or step.criterion is None:
            raise ValueError(f"{step.key} names no team or no criterion")
        spec = self.settings.spec(step.criterion)
        season = self.plan.season
        members = self.plan.members(team)
        packs = [pack for member in members if (pack := self._pack(member.player_id)) is not None]
        if not packs:
            self.record(step, Outcome.NOT_STARTED, note="no source packs for the team")
            return
        digest = packs_digest(packs)
        subject = team_subject(team)

        def file(stored: StoredFinding) -> None:
            """The team's finding, under each of its players."""
            for member in members:
                copy = stored.finding.model_copy(update={"player_id": member.player_id})
                self.store.save_finding(season, stored.model_copy(update={"finding": copy}))

        stored = self.store.finding(season, subject, spec.criterion)
        if stored is not None and stored.fresh_for(digest, self.settings.judge_version):
            file(stored)
            self.record(step, Outcome.CACHED)
            return
        sources = {link for pack in packs for link in pack.sources}

        def accept(reply: ModelReply) -> ParsedFinding:
            parsed = parse_finding(
                reply, subject=subject, spec=spec, as_of=self.today, sources=sources
            )
            judged = self._stored(step, parsed, digest)
            self.store.save_finding(season, judged)
            file(judged)
            return parsed

        await self.call(step, self.prompts.team(spec, team, packs, self.today), accept)


__all__ = [
    "BudgetTooSmallError",
    "Outcome",
    "RunReport",
    "StepRecord",
    "StopReason",
    "run_research",
]
