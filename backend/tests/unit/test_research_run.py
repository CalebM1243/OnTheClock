from __future__ import annotations

import asyncio
import json
import logging
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ontheclock.research import run as run_module
from ontheclock.research.client import ModelCallError, ModelReply, ModelRequest
from ontheclock.research.costs import UnknownModelError, Usage
from ontheclock.research.plan import (
    Plan,
    ResearchPlayer,
    ResearchSettings,
    Step,
    StepKind,
    build_plan,
    estimate,
)
from ontheclock.research.prompts import GATHER_VERSION
from ontheclock.research.run import (
    BudgetTooSmallError,
    Outcome,
    RunReport,
    StopReason,
    run_research,
)
from ontheclock.research.store import ResearchStore
from tests.research_helpers import (
    ESCALATE_USED,
    GATHER_USED,
    JUDGE_USED,
    NOW,
    PRICES,
    SEASON,
    TEAM_USED,
    TODAY,
    PlainPrompts,
    ScriptedModel,
    finding_reply,
    links,
    model_for,
    pack_for,
    player,
    settings,
)

D = Decimal
PLENTY = D("1000")
GATHER = PRICES.cost("gatherer", GATHER_USED)
STRONG = PRICES.cost("strong", JUDGE_USED)
LIGHT = PRICES.cost("light", JUDGE_USED)
TEAM = PRICES.cost("strong", TEAM_USED)
ESCALATION = PRICES.cost("strongest", ESCALATE_USED)
PLAYER_JUDGES = 4 * STRONG + 2 * LIGHT


async def run(
    store: ResearchStore,
    players: list[ResearchPlayer],
    model: ScriptedModel,
    config: ResearchSettings,
    *,
    cap: Decimal = PLENTY,
    plan: Plan | None = None,
    now: datetime = NOW,
    **options: Any,
) -> RunReport:
    return await run_research(
        plan or build_plan(players, store, config, now.date()),
        client=model,
        prompts=PlainPrompts(),
        store=store,
        settings=config,
        prices=PRICES,
        cap=cap,
        today=now.date(),
        clock=lambda: now,
        **options,
    )


def by_key(report: RunReport) -> dict[str, Any]:
    return {step.key: step for step in report.steps}


def saved_reports(root: Path) -> list[dict[str, Any]]:
    return [json.loads(path.read_text()) for path in sorted((root / "runs").glob("*.json"))]


async def test_a_full_run_gathers_judges_and_files_everything(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    players = [player(1, "KC"), player(2, "KC"), player(3, None)]
    report = await run(store, players, model, config)

    assert report.stop_reason is StopReason.COMPLETED
    assert len(model.said("gather")) == 3
    assert len(model.said("team")) == 1
    assert len(model.said("judge")) == 18
    assert not model.said("escalate")
    assert report.calls == 22
    assert report.spent == 3 * GATHER + TEAM + 3 * PLAYER_JUDGES
    assert report.by_model == {
        "gatherer": 3 * GATHER,
        "strong": TEAM + 12 * STRONG,
        "light": 6 * LIGHT,
    }
    assert sum(report.by_model.values()) == report.spent
    assert sum(step.cost for step in report.steps) == report.spent
    assert report.searches == 18
    # Each step says what its calls used: the plan's guesses are corrected from these.
    gathers = [step for step in report.steps if step.kind is StepKind.GATHER]
    assert [step.searches for step in gathers] == [6, 6, 6]
    assert sum(step.searches for step in report.steps) == report.searches
    assert all(step.input_tokens > 0 and step.output_tokens > 0 for step in report.steps)
    tokens_in = sum(step.input_tokens for step in gathers)
    largest = max(step.input_tokens for step in gathers)
    assert (
        f"  gather: 3 steps, {tokens_in:,} tokens in (the largest step {largest:,}), "
        f"{sum(step.output_tokens for step in gathers):,} out, 18 searches"
    ) in report.summary().split("\n")
    assert "  judge: 18 steps, " in report.summary()
    assert "escalate:" not in report.summary()
    assert (report.calls_of_unknown_cost, report.escalations) == (0, 0)
    assert {step.outcome for step in report.steps} == {Outcome.DONE}
    assert [step.key for step in report.steps] == [
        step.key
        for step in build_plan(players, ResearchStore(tmp_path / "empty"), config, TODAY).steps
    ]

    # The team's call saw both of its players' packs, in the plan's order.
    assert model.said("team")[0].prompt.text == "team KC scheme_team sleeper:1,sleeper:2"
    # Every call was sent with its step's model and limits.
    assert {(r.kind, r.model, r.limits) for r in model.said("gather")} == {
        (StepKind.GATHER, "gatherer", config.gather_limits)
    }
    assert {r.model for r in model.said("judge sleeper:1 age_arc")} == {"light"}
    assert {r.limits for r in model.said("judge")} == {config.judge_limits}
    assert {r.limits for r in model.said("team")} == {config.team_limits}

    pack = store.pack(SEASON, "sleeper:1")
    assert pack is not None
    assert (pack.sources, pack.gathered_at, pack.model, pack.prompt_version) == (
        links("sleeper:1"),
        NOW,
        "gatherer",
        GATHER_VERSION,
    )
    findings = store.findings(SEASON)
    assert len(findings) == 18 + 2
    scheme = [f for f in findings if f.criterion == "scheme_team"]
    assert [f.player_id for f in scheme] == ["sleeper:1", "sleeper:2"]
    assert scheme[0].model_copy(update={"player_id": "sleeper:2"}) == scheme[1]
    assert all(f.as_of == TODAY for f in findings)
    stored = store.finding(SEASON, "sleeper:1", "usage_role")
    assert stored is not None
    assert (stored.model, stored.judged_at, stored.pack_digest, stored.escalated) == (
        "strong",
        NOW,
        pack.digest,
        False,
    )
    assert store.finding(SEASON, "team:KC", "scheme_team") is not None

    (saved,) = saved_reports(tmp_path)
    assert saved == report.model_dump(mode="json")
    assert saved["run_id"] == "20270820T150000_000000Z"
    assert saved["spent"] == str(report.spent)
    assert "completed" in report.summary()
    assert f"spent ${report.spent.quantize(D('0.01'))} of a $1000.00 cap" in report.summary()


async def test_a_second_run_makes_no_calls(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    players = [player(1, "KC"), player(2, None)]
    first_plan = build_plan(players, store, config, TODAY)
    await run(store, players, model_for(config), config)

    again = model_for(config)
    assert not build_plan(players, store, config, TODAY).steps
    report = await run(store, players, again, config, run_id="second")
    assert (report.calls, report.spent) == (0, D(0))
    assert report.steps == ()
    assert not again.requests

    # Even a plan made before the first run finds everything done when it runs.
    stale = await run(store, players, again, config, plan=first_plan, run_id="stale-plan")
    assert not again.requests
    assert stale.spent == 0
    assert {step.outcome for step in stale.steps} == {Outcome.CACHED}
    assert stale.count(Outcome.CACHED) == len(first_plan.steps)
    assert len(saved_reports(tmp_path)) == 3


async def test_a_new_judge_prompt_reruns_the_judges_on_the_same_packs(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    players = [player(1, "KC")]
    await run(store, players, model_for(settings()), settings())
    newer = settings(judge_version="next")
    model = model_for(newer)
    report = await run(store, players, model, newer, run_id="rejudge")
    assert not model.said("gather")
    assert (len(model.said("team")), len(model.said("judge"))) == (1, 6)
    assert report.spent == TEAM + PLAYER_JUDGES
    stored = store.finding(SEASON, "sleeper:1", "usage_role")
    assert stored is not None
    assert stored.prompt_version == "next"


async def test_an_old_pack_is_gathered_and_judged_again(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(pack_max_age_days=3)
    players = [player(1, None)]
    await run(store, players, model_for(config), config)
    later = NOW + timedelta(days=4)
    model = model_for(config)
    model.script["gather"] = [
        ModelReply("Newer made-up notes. " * 40, GATHER_USED, sources=links("sleeper:1"))
    ]
    report = await run(store, players, model, config, now=later, run_id="later")
    assert (len(model.said("gather")), len(model.said("judge"))) == (1, 6)
    assert report.spent == GATHER + PLAYER_JUDGES
    pack = store.pack(SEASON, "sleeper:1")
    assert pack is not None
    assert pack.gathered_at == later
    assert all(f.as_of == later.date() for f in store.findings(SEASON))


async def test_a_cap_under_the_expected_cost_stops_before_any_call(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    # Limits small enough that the last call's reservation fits under the expected cost.
    config = settings(gather_limits=Usage(400_000, 16_000, 8))
    players = [player(1, "KC"), player(2, "KC")]
    expected = estimate(build_plan(players, store, config, TODAY), PRICES, config).expected
    model = model_for(config)
    with pytest.raises(BudgetTooSmallError, match=r"expected to cost \$\d+\.\d\d, over the \$"):
        await run(store, players, model, config, cap=expected - D("0.01"))
    assert not model.requests
    assert not (tmp_path / "runs").exists()
    report = await run(store, players, model, config, cap=expected)
    assert report.stop_reason is StopReason.COMPLETED  # the stand-in uses less than expected
    assert report.expected == expected


async def test_a_run_never_starts_a_call_that_might_pass_the_cap(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=1)
    players = [player(n, None) for n in (1, 2, 3)]
    gather_ceiling = PRICES.ceiling("gatherer", config.gather_limits)
    # Room for the first gather's reservation, and after it for one more, not two.
    cap = gather_ceiling + GATHER + D("0.001")
    model = model_for(config)
    report = await run(store, players, model, config, cap=cap, allow_partial=True)
    assert report.stop_reason is StopReason.BUDGET
    assert [r.prompt.text for r in model.requests] == ["gather sleeper:1", "gather sleeper:2"]
    assert report.spent == 2 * GATHER
    assert report.spent <= cap
    steps = by_key(report)
    assert steps["gather/sleeper:1"].outcome is Outcome.DONE
    assert steps["gather/sleeper:2"].outcome is Outcome.DONE
    third = steps["gather/sleeper:3"]
    assert (third.outcome, third.calls, third.cost) == (Outcome.NOT_STARTED, 0, 0)
    assert "could cost" in third.note
    assert "is left of the" in third.note
    assert report.count(Outcome.NOT_STARTED) == 1 + 18  # nothing was judged either
    assert report.count(Outcome.FAILED) == 0
    assert "budget" in report.summary()


async def test_a_run_that_stopped_for_money_is_picked_up_by_the_next(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=1)
    players = [player(n, None) for n in (1, 2)]
    cap = PRICES.ceiling("gatherer", config.gather_limits) + D("0.001")
    first = await run(store, players, model_for(config), config, cap=cap, allow_partial=True)
    assert first.stop_reason is StopReason.BUDGET
    assert first.count(Outcome.DONE) == 1

    model = model_for(config)
    second = await run(store, players, model, config, run_id="second")
    assert second.stop_reason is StopReason.COMPLETED
    assert [r.prompt.text for r in model.said("gather")] == ["gather sleeper:2"]
    assert len(store.findings(SEASON)) == 12


async def test_spending_stays_under_any_cap_with_calls_side_by_side(tmp_path: Path) -> None:
    rng = random.Random(11)  # noqa: S311 (test data, not secrets)
    for trial in range(40):
        store = ResearchStore(tmp_path / str(trial))
        config = settings(
            concurrency=rng.choice([1, 2, 4, 8]),
            max_failed_steps=1000,
            escalate_below=rng.choice([0.0, 0.5, 1.0]),
        )
        model = model_for(config, confidence=rng.choice([0.3, 0.8]))

        def answer(request: ModelRequest, model: ScriptedModel = model) -> ModelReply:
            roll = rng.random()
            if roll < 0.15:
                raise ModelCallError("made-up outage", retry=rng.random() < 0.5)
            if roll < 0.25:
                raise ModelCallError("made-up error", usage=Usage(rng.randrange(1000), 0))
            if roll < 0.35:
                return ModelReply("not what was asked for", JUDGE_USED)
            usual = model.usual(request)
            limits = request.limits
            used = Usage(
                rng.randrange(limits.input_tokens + 1),
                rng.randrange(limits.output_tokens + 1),
                rng.randrange(limits.searches + 1),
            )
            return ModelReply(usual.text, used, usual.sources)

        model.script[""] = [answer] * 500
        players = [player(n, rng.choice(["KC", "BUF", None])) for n in range(1, 7)]
        cap = D(rng.randrange(0, 2500)) / 100
        report = await run(store, players, model, config, cap=cap, allow_partial=True)
        assert report.spent <= cap, (trial, report.summary())
        assert report.stop_reason in (StopReason.COMPLETED, StopReason.BUDGET)
        assert sum(report.by_model.values()) == report.spent
        assert sum(step.cost for step in report.steps) == report.spent
        assert sum(step.calls for step in report.steps) == report.calls == len(model.requests)
        assert model.most_in_flight <= config.concurrency
        if report.stop_reason is StopReason.COMPLETED:
            assert report.count(Outcome.NOT_STARTED) <= len(players) * 7  # only for lack of a pack


async def test_a_call_waits_for_room_that_calls_still_out_will_free(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=4)
    ceiling = PRICES.ceiling("gatherer", config.gather_limits)
    # Never room for two gathering calls at once, always room for the next one alone.
    cap = 4 * GATHER + ceiling
    assert cap < 2 * ceiling
    model = model_for(config)
    players = [player(n, None) for n in range(1, 5)]
    plan = build_plan(players, store, config, TODAY)
    gathers = Plan(SEASON, plan.players, plan.of(StepKind.GATHER))
    report = await run(store, players, model, config, cap=cap, plan=gathers, allow_partial=True)
    assert report.stop_reason is StopReason.COMPLETED
    assert report.count(Outcome.DONE) == 4
    assert model.most_in_flight == 1
    assert report.spent == 4 * GATHER


async def test_calls_run_side_by_side_up_to_the_setting(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=3)
    model = model_for(config, hold=asyncio.Event())
    players = [player(n, None) for n in range(1, 8)]
    task = asyncio.create_task(run(store, players, model, config))
    for _ in range(50):
        await asyncio.sleep(0)
    assert model.in_flight == 3
    assert model.hold is not None
    model.hold.set()
    report = await task
    assert report.stop_reason is StopReason.COMPLETED
    assert model.most_in_flight == 3


async def test_a_reply_over_its_limits_is_paid_and_stops_the_run(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=1)
    model = model_for(config)
    over = Usage(config.gather_limits.input_tokens + 200_000, 16_000, 8)
    model.script["gather sleeper:1"] = [
        ModelReply("Made-up notes. " * 40, over, sources=links("sleeper:1"))
    ]
    caplog.set_level(logging.ERROR)
    report = await run(store, [player(1, None), player(2, None)], model, config)
    assert report.stop_reason is StopReason.OVER_LIMITS
    assert len(model.requests) == 1
    assert report.spent == PRICES.cost("gatherer", over)
    assert report.spent > PRICES.ceiling("gatherer", config.gather_limits)
    first = by_key(report)["gather/sleeper:1"]
    assert first.outcome is Outcome.DONE  # what was paid for is kept
    assert store.pack(SEASON, "sleeper:1") is not None
    assert report.count(Outcome.NOT_STARTED) == len(report.steps) - 1
    assert "used more than its limits" in caplog.text


async def test_a_failed_call_is_charged_what_it_used_or_all_it_could_have(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["gather sleeper:1"] = [ModelCallError("made-up outage")]
    model.script["judge sleeper:1 usage_role"] = [
        ModelCallError("made-up overload", usage=Usage(500, 0))
    ]
    report = await run(store, [player(1, None)], model, config)
    assert report.stop_reason is StopReason.COMPLETED
    steps = by_key(report)
    ceiling = PRICES.ceiling("gatherer", config.gather_limits)
    gathered = steps["gather/sleeper:1"]
    assert (gathered.outcome, gathered.calls, gathered.cost) == (Outcome.DONE, 2, ceiling + GATHER)
    assert gathered.note == "the call failed: made-up outage"
    judged = steps["judge/sleeper:1/usage_role"]
    assert (judged.outcome, judged.calls) == (Outcome.DONE, 2)
    assert judged.cost == PRICES.cost("strong", Usage(500, 0)) + STRONG
    # What a failed call said it used is counted with the step; a call that said
    # nothing adds nothing.
    other = steps["judge/sleeper:1/injury_risk"]
    assert judged.input_tokens == 500 + other.input_tokens
    assert judged.output_tokens == other.output_tokens
    assert (gathered.searches, gathered.input_tokens > 0) == (6, True)
    assert report.calls_of_unknown_cost == 1
    assert "1 calls gave no usage" in report.summary()
    assert report.spent == ceiling + GATHER + PRICES.cost("strong", Usage(500, 0)) + PLAYER_JUDGES


async def test_a_call_that_says_not_to_retry_is_not_retried(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["judge sleeper:1 age_arc"] = [
        ModelCallError("the model declined", usage=Usage(900, 10), retry=False)
    ]
    report = await run(store, [player(1, None)], model, config)
    step = by_key(report)["judge/sleeper:1/age_arc"]
    assert (step.outcome, step.calls, step.note) == (
        Outcome.FAILED,
        1,
        "the call failed: the model declined",
    )
    assert len(model.said("judge sleeper:1 age_arc")) == 1
    assert store.finding(SEASON, "sleeper:1", "age_arc") is None
    assert report.stop_reason is StopReason.COMPLETED
    assert "failed judge/sleeper:1/age_arc: the call failed: the model declined" in report.summary()


async def test_a_reply_that_cannot_be_used_is_asked_for_once_more(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["judge sleeper:1 usage_role"] = [ModelReply("I think he is good.", JUDGE_USED)]
    model.script["judge sleeper:1 injury_risk"] = [
        ModelReply("no", JUDGE_USED),
        ModelReply("{}", JUDGE_USED),
    ]
    report = await run(store, [player(1, None)], model, config)
    steps = by_key(report)
    once_more = steps["judge/sleeper:1/usage_role"]
    assert (once_more.outcome, once_more.calls, once_more.cost) == (Outcome.DONE, 2, 2 * STRONG)
    assert once_more.note == "the reply is not JSON"
    twice = steps["judge/sleeper:1/injury_risk"]
    assert (twice.outcome, twice.calls, twice.cost) == (Outcome.FAILED, 2, 2 * STRONG)
    assert twice.note == "the reply is not JSON; the reply is not a valid finding (confidence)"
    assert store.finding(SEASON, "sleeper:1", "injury_risk") is None
    assert report.spent == GATHER + PLAYER_JUDGES + 2 * STRONG


async def test_a_gathering_reply_must_be_a_source_pack(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    long_enough = "Made-up notes. " * 40
    model.script["gather sleeper:1"] = [
        ModelReply("too short", GATHER_USED, sources=links("sleeper:1")),
        ModelReply(long_enough, GATHER_USED, sources=("not a link", "javascript:alert(1)")),
    ]
    model.script["gather sleeper:2"] = [
        ModelReply("x" * 200_000, GATHER_USED, sources=(*links("sleeper:2"), "junk") * 100)
    ]
    report = await run(store, [player(1, None), player(2, None)], model, config)
    steps = by_key(report)
    failed = steps["gather/sleeper:1"]
    assert failed.outcome is Outcome.FAILED
    assert failed.note == (
        "the reply is too short to be a source pack; the reply names no pages it read"
    )
    assert store.pack(SEASON, "sleeper:1") is None
    # Nothing to judge from, so his judges never ran (and cost nothing).
    judge = steps["judge/sleeper:1/usage_role"]
    assert (judge.outcome, judge.note) == (Outcome.NOT_STARTED, "no source pack to judge from")
    assert not model.said("judge sleeper:1")
    # An overlong reply is cut to size and kept, with its good links once each.
    pack = store.pack(SEASON, "sleeper:2")
    assert pack is not None
    assert len(pack.text) == 80_000
    assert pack.sources == links("sleeper:2")


async def test_notes_cut_at_the_output_limit_are_kept_marked_and_counted(tmp_path: Path) -> None:
    # A reply that ran into its limit stops mid-notes. The searching is paid for, so
    # the pack is kept, but it must not pass for whole notes: the last sections (the
    # birth date line among them) may be missing.
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    notes = "Made-up notes. " * 40
    model.script["gather sleeper:1"] = [
        ModelReply(notes, GATHER_USED, sources=links("sleeper:1"), complete=False)
    ]
    model.script["gather sleeper:2"] = [
        ModelReply("x" * 200_000, GATHER_USED, sources=links("sleeper:2"))
    ]
    players = [player(1, None), player(2, None), player(3, None)]
    report = await run(store, players, model, config)
    cut = {n: store.pack(SEASON, f"sleeper:{n}") for n in (1, 2, 3)}
    assert [pack is not None and pack.cut for pack in cut.values()] == [True, True, False]
    assert report.packs_cut == 2
    assert (
        "notes cut short at the output limit: 2 players (kept and judged; their last "
        "sections may be missing)"
    ) in report.summary().splitlines()
    # His judges still ran.
    assert by_key(report)["judge/sleeper:1/usage_role"].outcome is Outcome.DONE
    # Nothing is gathered the second time, so nothing is counted.
    again = await run(store, players, model, config)
    assert again.packs_cut == 0  # nothing gathered this time


async def test_a_run_stops_after_too_many_failed_steps(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(max_failed_steps=3, concurrency=1)
    model = model_for(config)
    model.script["gather"] = [ModelCallError("made-up outage", usage=Usage(10, 0))] * 100
    players = [player(n, None) for n in range(1, 9)]
    report = await run(store, players, model, config)
    assert report.stop_reason is StopReason.FAILURES
    assert len(model.requests) == 6  # three steps, two tries each
    assert report.count(Outcome.FAILED) == 3
    assert report.count(Outcome.NOT_STARTED) == len(report.steps) - 3
    assert report.spent == 6 * PRICES.cost("gatherer", Usage(10, 0))


async def test_a_call_that_never_answers_is_given_up_and_charged_in_full(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(call_timeout_seconds=0.05)
    model = model_for(config)

    async def never(request: ModelRequest) -> ModelReply:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    usual = model.complete

    async def complete(request: ModelRequest) -> ModelReply:
        if request.prompt.text == "gather sleeper:1":
            model.requests.append(request)
            return await never(request)
        return await usual(request)

    model.complete = complete  # type: ignore[method-assign]
    report = await run(store, [player(1, None), player(2, None)], model, config)
    step = by_key(report)["gather/sleeper:1"]
    assert (step.outcome, step.calls) == (Outcome.FAILED, 2)
    assert step.note == "no reply in time; no reply in time"
    assert step.cost == 2 * PRICES.ceiling("gatherer", config.gather_limits)
    assert report.calls_of_unknown_cost == 2
    assert report.stop_reason is StopReason.COMPLETED
    assert store.pack(SEASON, "sleeper:2") is not None


async def test_an_unsure_judge_is_escalated_to_the_strongest_model(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    usage, age = config.spec("usage_role"), config.spec("age_arc")
    source = links("sleeper:1")[:1]
    model.script["judge sleeper:1 usage_role"] = [
        ModelReply(finding_reply(usage, source, confidence=0.3, points_pct=0.02), JUDGE_USED)
    ]
    model.script["escalate sleeper:1 usage_role"] = [
        ModelReply(finding_reply(usage, source, confidence=0.9, points_pct=0.11), ESCALATE_USED)
    ]
    # Unsure too, but age is not a criterion that is escalated.
    model.script["judge sleeper:1 age_arc"] = [
        ModelReply(finding_reply(age, source, confidence=0.1), JUDGE_USED)
    ]
    report = await run(store, [player(1, None)], model, config)
    (escalation,) = model.said("escalate")
    assert escalation.prompt.text == "escalate sleeper:1 usage_role 0.3"
    assert (escalation.kind, escalation.model, escalation.limits) == (
        StepKind.ESCALATE,
        "strongest",
        config.escalate_limits,
    )
    assert report.escalations == 1
    assert report.spent == GATHER + PLAYER_JUDGES + ESCALATION
    assert report.by_model["strongest"] == ESCALATION
    keys = [step.key for step in report.steps]
    judged = keys.index("judge/sleeper:1/usage_role")
    assert keys[judged + 1] == "escalate/sleeper:1/usage_role"
    assert "1 escalated" in report.summary()
    stored = store.finding(SEASON, "sleeper:1", "usage_role")
    assert stored is not None
    assert (stored.escalated, stored.first_confidence, stored.model) == (True, 0.3, "strongest")
    assert (stored.finding.confidence, stored.finding.points_pct) == (0.9, 0.11)
    kept = store.finding(SEASON, "sleeper:1", "age_arc")
    assert kept is not None
    assert (kept.escalated, kept.finding.confidence) == (False, 0.1)
    # Settled: a second run has nothing to do.
    assert not build_plan([player(1, None)], store, config, TODAY).steps


async def test_a_confidence_right_at_the_line_is_not_escalated(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(escalate_below=0.5)
    model = model_for(config, confidence=0.5)
    report = await run(store, [player(1, None)], model, config)
    assert not model.said("escalate")
    assert report.escalations == 0


async def test_the_first_finding_stays_when_the_escalation_fails(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config, confidence=0.3)
    model.script["escalate sleeper:1 usage_role"] = [
        ModelReply("no", ESCALATE_USED),
        ModelReply("still no", ESCALATE_USED),
    ]
    report = await run(store, [player(1, None)], model, config)
    assert len(model.said("escalate")) == 2 + 1  # usage twice, injury once
    assert report.escalations == 1
    failed = by_key(report)["escalate/sleeper:1/usage_role"]
    assert (failed.outcome, failed.calls, failed.cost) == (Outcome.FAILED, 2, 2 * ESCALATION)
    stored = store.finding(SEASON, "sleeper:1", "usage_role")
    assert stored is not None
    assert (stored.escalated, stored.finding.confidence, stored.model) == (False, 0.3, "strong")


async def test_an_escalation_cut_off_by_the_cap_is_made_by_the_next_run(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    one = player(1, None)
    store.save_pack(pack_for(one))
    only_usage = settings(
        criteria=tuple(s for s in settings().criteria if s.criterion == "usage_role"),
        concurrency=1,
    )
    model = model_for(only_usage, confidence=0.3)
    judge_ceiling = PRICES.ceiling("strong", only_usage.judge_limits)
    first = await run(store, [one], model, only_usage, cap=judge_ceiling, allow_partial=True)
    assert first.stop_reason is StopReason.BUDGET
    assert [r.prompt.text.split()[0] for r in model.requests] == ["judge"]
    waiting = store.finding(SEASON, "sleeper:1", "usage_role")
    assert waiting is not None
    assert not waiting.escalated

    model = model_for(only_usage, confidence=0.9)
    second = await run(store, [one], model, only_usage, run_id="second")
    assert [r.prompt.text for r in model.requests] == ["escalate sleeper:1 usage_role 0.3"]
    assert second.spent == ESCALATION
    steps = by_key(second)
    assert steps["judge/sleeper:1/usage_role"].outcome is Outcome.CACHED
    assert steps["escalate/sleeper:1/usage_role"].outcome is Outcome.DONE
    done = store.finding(SEASON, "sleeper:1", "usage_role")
    assert done is not None
    assert (done.escalated, done.first_confidence, done.finding.confidence) == (True, 0.3, 0.9)
    assert not build_plan([one], store, only_usage, TODAY).steps


async def test_what_judges_may_not_say_is_removed_and_counted(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    injury = config.spec("injury_risk")
    good = links("sleeper:1")[0]
    model.script["judge sleeper:1 injury_risk"] = [
        ModelReply(
            finding_reply(
                injury,
                [good, "https://elsewhere.example/invented", links("sleeper:2")[0]],
                points_pct=-0.4,
            ),
            JUDGE_USED,
        )
    ]
    report = await run(store, [player(1, None), player(2, None)], model, config)
    assert (report.evidence_dropped, report.effects_dropped) == (2, 1)
    assert "2 links that were not in the source pack, 1 effects" in report.summary()
    stored = store.finding(SEASON, "sleeper:1", "injury_risk")
    assert stored is not None
    assert stored.finding.evidence == (good,)
    assert stored.finding.points_pct is None
    assert stored.evidence_dropped == 2


async def test_a_finding_citing_only_pages_outside_the_pack_is_not_kept(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    upside = config.spec("upside_contingency")
    invented = ModelReply(finding_reply(upside, ["https://elsewhere.example/invented"]), JUDGE_USED)
    model.script["judge sleeper:1 upside_contingency"] = [invented, invented]
    report = await run(store, [player(1, None)], model, config)
    step = by_key(report)["judge/sleeper:1/upside_contingency"]
    assert step.outcome is Outcome.FAILED
    assert "cites nothing from the source pack" in step.note
    assert store.finding(SEASON, "sleeper:1", "upside_contingency") is None


async def test_a_team_is_judged_once_from_the_packs_it_has(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["gather sleeper:2"] = [ModelCallError("made-up outage", retry=False)]
    scheme = config.spec("scheme_team")
    # The team's judge may cite any of its players' pages, and nobody else's.
    model.script["team KC"] = [
        ModelReply(finding_reply(scheme, [links("sleeper:3")[1], links("sleeper:4")[0]]), TEAM_USED)
    ]
    players = [player(1, "KC"), player(2, "KC"), player(3, "KC"), player(4, "BUF")]
    report = await run(store, players, model, config)
    assert [r.prompt.text for r in model.said("team")] == [
        "team KC scheme_team sleeper:1,sleeper:3",
        "team BUF scheme_team sleeper:4",
    ]
    assert report.evidence_dropped == 1
    filed = {
        f.player_id: f.evidence for f in store.findings(SEASON) if f.criterion == "scheme_team"
    }
    assert filed == {
        "sleeper:1": (links("sleeper:3")[1],),
        "sleeper:2": (links("sleeper:3")[1],),  # no pack of his own, same team outlook
        "sleeper:3": (links("sleeper:3")[1],),
        "sleeper:4": (links("sleeper:4")[0],),
    }
    # Next time his pack arrives, the team is judged again from all three.
    again = model_for(config)
    await run(store, players, again, config, run_id="second")
    assert [r.prompt.text for r in again.said("team")] == [
        "team KC scheme_team sleeper:1,sleeper:2,sleeper:3"
    ]
    assert len(again.said("judge")) == 6


async def test_a_team_without_any_pack_is_not_judged(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["gather"] = [ModelCallError("made-up outage", retry=False)]
    report = await run(store, [player(1, "KC")], model, config)
    step = by_key(report)["team/KC/scheme_team"]
    assert (step.outcome, step.note) == (Outcome.NOT_STARTED, "no source packs for the team")
    assert not model.said("team")


async def test_a_lost_copy_of_a_team_finding_is_filed_again_for_free(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    players = [player(1, "KC"), player(2, "KC")]
    await run(store, players, model_for(config), config)
    (tmp_path / SEASON / "findings" / "sleeper_2" / "scheme_team.json").unlink()
    plan = build_plan(players, store, config, TODAY)
    assert [step.key for step in plan.steps] == ["team/KC/scheme_team"]
    model = model_for(config)
    report = await run(store, players, model, config, plan=plan, run_id="second")
    assert not model.requests
    assert report.steps[0].outcome is Outcome.CACHED
    assert store.finding(SEASON, "sleeper:2", "scheme_team") is not None


async def test_an_error_nobody_planned_for_ends_the_run_and_is_charged(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=2)
    model = model_for(config)
    release = asyncio.Event()

    async def slow(request: ModelRequest) -> ModelReply:
        await release.wait()
        raise AssertionError("unreachable")

    usual = model.complete

    async def complete(request: ModelRequest) -> ModelReply:
        if request.prompt.text == "gather sleeper:1":
            model.requests.append(request)
            return await slow(request)
        if request.prompt.text == "gather sleeper:2":
            model.requests.append(request)
            await asyncio.sleep(0)
            raise KeyError("a bug in the client")
        return await usual(request)

    model.complete = complete  # type: ignore[method-assign]
    players = [player(n, None) for n in (1, 2, 3)]
    with pytest.raises(KeyError, match="a bug in the client"):
        await run(store, players, model, config)
    assert [r.prompt.text for r in model.requests] == ["gather sleeper:1", "gather sleeper:2"]
    (saved,) = saved_reports(tmp_path)
    assert saved["stop_reason"] == "error"
    # Both calls that were out are charged all they could have cost.
    assert D(saved["spent"]) == 2 * PRICES.ceiling("gatherer", config.gather_limits)
    assert saved["calls_of_unknown_cost"] == 2
    assert {step["outcome"] for step in saved["steps"]} == {"not_started"}


async def test_a_cancelled_run_charges_its_open_calls_and_leaves_a_report(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(concurrency=2)
    model = model_for(config, hold=asyncio.Event())
    players = [player(n, None) for n in (1, 2, 3)]
    task = asyncio.create_task(run(store, players, model, config))
    for _ in range(20):
        await asyncio.sleep(0)
    assert model.in_flight == 2
    task.cancel("stop now")
    with pytest.raises(asyncio.CancelledError, match="stop now"):
        await task
    assert model.in_flight == 0
    (saved,) = saved_reports(tmp_path)
    assert saved["stop_reason"] == "cancelled"
    assert D(saved["spent"]) == 2 * PRICES.ceiling("gatherer", config.gather_limits)
    assert saved["calls"] == 2


async def test_a_model_without_a_price_stops_the_run_before_any_call(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(escalate_model="claude-nobody")
    model = model_for(config)
    with pytest.raises(UnknownModelError, match="claude-nobody"):
        await run(store, [player(1, None)], model, config)
    assert not model.requests


async def test_a_plan_for_another_season_is_refused(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    plan = build_plan([player(1)], store, settings(), TODAY)
    other = settings(season="2028")
    with pytest.raises(ValueError, match="different season"):
        await run(store, [], model_for(other), other, plan=plan)


async def test_a_report_that_cannot_be_saved_is_still_returned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = ResearchStore(tmp_path)
    config = settings()

    def full(run_id: str, report: dict[str, Any]) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(store, "save_run", full)
    caplog.set_level(logging.ERROR)
    report = await run(store, [player(1, None)], model_for(config), config)
    assert report.stop_reason is StopReason.COMPLETED
    assert "could not be saved" in caplog.text


async def test_a_cap_of_nothing_spends_nothing(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    report = await run(store, [player(1, None)], model, config, cap=D(0), allow_partial=True)
    assert (report.stop_reason, report.spent, report.calls) == (StopReason.BUDGET, D(0), 0)
    assert not model.requests
    assert report.count(Outcome.NOT_STARTED) == len(report.steps)


@pytest.mark.parametrize(
    ("kind", "fields", "message"),
    [
        (StepKind.GATHER, {}, "names no player"),
        (StepKind.JUDGE, {"player": player(1, None)}, "names no player or no criterion"),
        (StepKind.JUDGE, {"criterion": "usage_role"}, "names no player or no criterion"),
        (StepKind.TEAM, {"criterion": "scheme_team"}, "names no team or no criterion"),
        (StepKind.TEAM, {"team": "KC"}, "names no team or no criterion"),
    ],
)
async def test_a_step_built_wrongly_by_hand_ends_the_run_before_any_call(
    tmp_path: Path, kind: StepKind, fields: dict[str, Any], message: str
) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    broken = Step(kind, "broken", "strong", config.judge_limits, config.judge_expected, **fields)
    plan = Plan(season=SEASON, players=(), steps=(broken,))
    with pytest.raises(ValueError, match=message):
        await run(store, [], model, config, plan=plan)
    assert not model.requests
    (saved,) = saved_reports(tmp_path)
    assert (saved["stop_reason"], D(saved["spent"]), saved["calls"]) == ("error", D(0), 0)


async def test_a_reply_the_cache_cannot_hold_is_a_failed_call_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The runner cuts a pack to the size the cache holds. If the two ever disagree,
    # the call is recorded as failed (and paid for) and the run goes on.
    monkeypatch.setattr(run_module, "MAX_PACK_CHARS", 200_000)
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    model.script["gather sleeper:1"] = [
        ModelReply("x" * 100_000, GATHER_USED, sources=links("sleeper:1")),
        ModelReply("x" * 100_000, GATHER_USED, sources=links("sleeper:1")),
    ]
    report = await run(store, [player(1, None), player(2, None)], model, config)
    failed = by_key(report)["gather/sleeper:1"]
    assert failed.outcome is Outcome.FAILED
    assert failed.note == "; ".join(["the reply does not make a source pack"] * 2)
    assert failed.cost == 2 * GATHER
    assert report.stop_reason is StopReason.COMPLETED
    assert store.pack(SEASON, "sleeper:2") is not None


async def test_the_first_reason_to_stop_is_the_one_reported(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings(max_failed_steps=1, concurrency=2)
    model = model_for(config)
    model.hold = asyncio.Event()
    over = Usage(config.gather_limits.input_tokens + 200_000, 16_000, 8)
    # Two calls out side by side: one fails for good, the other comes back over its
    # limits. Whichever is settled first names the reason; the other does not replace it.
    model.script["gather sleeper:1"] = [ModelCallError("refused", retry=False)]
    model.script["gather sleeper:2"] = [
        ModelReply("Made-up notes. " * 40, over, sources=links("sleeper:2"))
    ]

    task = asyncio.create_task(run(store, [player(1, None), player(2, None)], model, config))
    for _ in range(50):
        await asyncio.sleep(0)
    assert model.in_flight == 2
    model.hold.set()
    report = await task
    assert report.stop_reason in (StopReason.FAILURES, StopReason.OVER_LIMITS)
    assert report.stop_reason is StopReason.FAILURES  # settled first: it was planned first
    assert len(model.requests) == 2


async def test_a_run_reads_the_clock_when_it_is_given_none(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    before = datetime.now(UTC)
    report = await run_research(
        build_plan([], store, config, TODAY),
        client=model_for(config),
        prompts=PlainPrompts(),
        store=store,
        settings=config,
        prices=PRICES,
        cap=D(1),
        today=TODAY,
    )
    assert before <= report.started_at <= report.finished_at <= datetime.now(UTC)
    assert report.stop_reason is StopReason.COMPLETED


async def test_a_run_that_crosses_midnight_judges_what_it_gathered(tmp_path: Path) -> None:
    # The run starts a second before midnight UTC (early evening in the US). Packs are
    # stamped with the clock, so most are dated the next day. They are still this run's.
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    started = NOW.replace(hour=23, minute=59, second=59)
    ticks = 0

    def clock() -> datetime:
        nonlocal ticks
        ticks += 1
        return started + timedelta(seconds=ticks - 1)

    players = [player(1, "KC"), player(2, "KC"), player(3, "BUF"), player(4, None)]
    report = await run_research(
        build_plan(players, store, config, started.date()),
        client=model,
        prompts=PlainPrompts(),
        store=store,
        settings=config,
        prices=PRICES,
        cap=PLENTY,
        today=started.date(),
        clock=clock,
    )
    gathered = [store.pack(SEASON, one.player_id) for one in players]
    assert all(pack is not None for pack in gathered)
    assert {pack.gathered_at.date() for pack in gathered if pack is not None} == {
        started.date() + timedelta(days=1)
    }
    assert report.stop_reason is StopReason.COMPLETED
    assert report.count(Outcome.DONE) == len(report.steps)
    assert report.count(Outcome.NOT_STARTED) == 0
    # Both teams were judged from all of their players' packs, once.
    assert [r.prompt.text for r in model.said("team")] == [
        "team KC scheme_team sleeper:1,sleeper:2",
        "team BUF scheme_team sleeper:3",
    ]
    # The next day's run has nothing left to pay for.
    next_day = started.date() + timedelta(days=1)
    assert not build_plan(players, store, config, next_day).steps
    assert not build_plan(players, store, config, started.date()).steps


async def test_two_runs_started_in_the_same_second_keep_both_reports(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    config = settings()
    moments = [NOW.replace(microsecond=1), NOW.replace(microsecond=2)]
    for moment in moments:
        await run(store, [], model_for(config), config, now=moment)
    assert len(saved_reports(tmp_path)) == 2


async def test_a_pack_on_its_last_day_lasts_the_run_that_planned_on_it(tmp_path: Path) -> None:
    # One pack is exactly as old as packs may be when the run starts, just before
    # midnight. The plan counted on it, so the run judges from it after midnight too.
    store = ResearchStore(tmp_path)
    config = settings()
    model = model_for(config)
    started = NOW.replace(hour=23, minute=59, second=59)
    oldest = started - timedelta(days=config.pack_max_age_days)
    store.save_pack(pack_for(player(1, "KC"), gathered_at=oldest))
    ticks = 0

    def clock() -> datetime:
        nonlocal ticks
        ticks += 1
        return started + timedelta(seconds=ticks)

    players = [player(1, "KC"), player(2, "KC")]
    plan = build_plan(players, store, config, started.date())
    assert [step.key for step in plan.of(StepKind.GATHER)] == ["gather/sleeper:2"]
    report = await run_research(
        plan,
        client=model,
        prompts=PlainPrompts(),
        store=store,
        settings=config,
        prices=PRICES,
        cap=PLENTY,
        today=started.date(),
        clock=clock,
    )
    assert report.count(Outcome.DONE) == len(report.steps)
    assert [r.prompt.text for r in model.said("team")] == [
        "team KC scheme_team sleeper:1,sleeper:2"
    ]
    assert len(model.said("judge sleeper:1")) == 6
