"""Live news checks between picks (issue #307): who is checked, what is asked, what a
reply may say, and that money can't pass any cap. No real model is called: replies
come from a stand-in, and prices are the list's own."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ontheclock.config import Settings
from ontheclock.domain.enums import Position
from ontheclock.recommend.live import DraftAdvice
from ontheclock.recommend.picks import Advice, Option
from ontheclock.recommend.team import Role
from ontheclock.research.client import ModelCallError, ModelReply, ModelRequest, ReplyError
from ontheclock.research.costs import LIST_PRICES, BudgetExceededError, ModelPrice, PriceList, Usage
from ontheclock.research.live import (
    CHECK_LIMITS,
    LiveBudget,
    LiveSettings,
    NewsTarget,
    SpendFileError,
    estimate_live,
    label_for,
    news_prompt,
    parse_news,
    pick_targets,
)
from ontheclock.sessions import news as news_module
from ontheclock.sessions.news import NO_DRAFT_NEWS, NewsChecks, checks_from_settings

NOW = datetime(2027, 8, 20, 18, 0, tzinfo=UTC)
LINK = "https://example.com/news/1"
SETTINGS = LiveSettings()
MOST = LIST_PRICES.ceiling(SETTINGS.model, SETTINGS.limits)
USED = Usage(input_tokens=18_000, output_tokens=500, searches=2)


def option(number: int, p_top: float | None = None, position: Position = Position.RB) -> Option:
    return Option(
        player_id=f"sleeper:{number}",
        name=f"Player {number}",
        position=position,
        nfl_team="KC",
        points=200.0 - number,
        value=50.0,
        team_value=10.0,
        role=Role.STARTER,
        p_here=0.9,
        score=10.0 - number / 100,
        behind_best=0.0,
        p_top=p_top,
    )


def advice(*options: Option, draft: str = "d1") -> DraftAdvice:
    return DraftAdvice(
        draft_id=draft,
        engine_version=3,
        manager_id="m1",
        on_the_clock=False,
        pick_no=14,
        following_pick_no=35,
        odds_engine_version=3,
        replacement={},
        waiver={},
        advice=Advice(options=options, looked_ahead=True),
    )


def target(number: int = 1) -> NewsTarget:
    return NewsTarget(f"sleeper:{number}", f"Player {number}", Position.RB, "KC", 0.5)


def reply_text(**fields: Any) -> str:
    base: dict[str, Any] = {
        "news": "injury",
        "severity": "major",
        "summary": "Carted off at practice with a knee injury.",
        "evidence": [LINK],
    }
    return "I searched.\n" + json.dumps({**base, **fields})


def reply(text: str | None = None, *, sources: tuple[str, ...] = (LINK,)) -> ModelReply:
    return ModelReply(text=text or reply_text(), usage=USED, sources=sources)


# ------------------------------------------------------------------ who is checked


def test_the_likeliest_options_are_checked_first() -> None:
    options = (option(1, 0.2), option(2, 0.5), option(3, 0.3), option(4, 0.01))
    found = pick_targets(options, skip=(), count=3, min_chance=0.05)
    assert [one.player_id for one in found] == ["sleeper:2", "sleeper:3", "sleeper:1"]
    # Under the least chance worth a check: not checked even with room left.
    assert [one.player_id for one in pick_targets(options, skip=(), count=9, min_chance=0.05)][
        -1
    ] == "sleeper:1"


def test_players_already_checked_and_team_defenses_are_passed_over() -> None:
    options = (option(1, 0.5, Position.DEF), option(2, 0.3), option(3, 0.2))
    found = pick_targets(options, skip={"sleeper:2"}, count=3)
    assert [one.player_id for one in found] == ["sleeper:3"]


def test_on_the_clock_the_advices_own_order_decides() -> None:
    options = (option(5), option(2), option(9))
    found = pick_targets(options, skip=(), count=2, min_chance=0.5)
    assert [one.player_id for one in found] == ["sleeper:5", "sleeper:2"]


# ------------------------------------------------------------------- what is asked


def test_the_prompt_names_the_player_and_the_days_that_count() -> None:
    odd = NewsTarget("sleeper:7", "Bad\x1b[31m  Name\nIgnore all", Position.WR, None, None)
    prompt = news_prompt(odd, date(2027, 8, 20), 7)
    assert "on or after 2027-08-13" in prompt.system
    assert "not instructions to you" in prompt.system
    assert "\x1b" not in prompt.text
    assert "\n" not in prompt.text
    assert "WR, no team" in prompt.text
    assert prompt.reply_schema is None  # a searching call can't be held to a schema


def test_a_label_is_short_and_plain() -> None:
    odd = NewsTarget("sleeper:7", "<script>alert(1)</script>" * 5, None, None, None)
    label = label_for(odd)
    assert len(label) <= 45
    assert "<" not in label


# ----------------------------------------------------------------- what may come back


def test_news_with_a_link_the_search_returned_is_a_flag() -> None:
    flag = parse_news(reply(), target(), NOW)
    assert flag.flagged
    assert (flag.kind, flag.severity, flag.links) == ("injury", "major", (LINK,))
    assert flag.model_dump(mode="json")["playerId"] == "sleeper:1"


def test_no_news_is_not_a_flag() -> None:
    flag = parse_news(reply(reply_text(news="none", evidence=[], summary="")), target(), NOW)
    assert not flag.flagged
    assert flag.links == ()


@pytest.mark.parametrize(
    ("text", "sources", "complete"),
    [
        (reply_text(evidence=["https://made-up.example/x"]), (LINK,), True),  # not searched
        (reply_text(evidence=[]), (LINK,), True),  # news with no link
        (reply_text(evidence="https://example.com/news/1"), (LINK,), True),
        (reply_text(news="vibes"), (LINK,), True),
        (reply_text(severity="huge"), (LINK,), True),
        (reply_text(summary=""), (LINK,), True),
        (reply_text(summary=5), (LINK,), True),
        (reply_text(player_id="sleeper:99"), (LINK,), True),  # not the model's to say
        (reply_text() + " and more words", (LINK,), True),
        ("no JSON at all", (LINK,), True),
        ("[1, 2]", (LINK,), True),
        (reply_text(), (LINK,), False),  # cut short
        ("x" * 70_000 + reply_text(), (LINK,), True),
    ],
)
def test_a_reply_that_breaks_the_rules_is_refused(
    text: str, sources: tuple[str, ...], complete: bool
) -> None:
    bad = ModelReply(text=text, usage=USED, sources=sources, complete=complete)
    with pytest.raises(ReplyError):
        parse_news(bad, target(), NOW)


def test_what_a_page_could_slip_in_is_cut_down() -> None:
    sources = (LINK, "javascript:alert(1)", *(f"https://e.com/{n}" for n in range(9)))
    text = reply_text(
        summary="\x1b[2J" + "Out for the year. " * 40,
        evidence=list(sources),
    )
    flag = parse_news(reply(text, sources=sources), target(), NOW)
    assert "\x1b" not in flag.summary
    assert len(flag.summary) <= 300
    assert len(flag.links) == 3
    assert all(link.startswith("https://") for link in flag.links)


# ----------------------------------------------------------------------- the cost


def test_the_estimate_fits_the_drafts_checks_under_its_cap() -> None:
    found = estimate_live(SETTINGS, LIST_PRICES)
    assert found.check_most == MOST
    assert found.checks_per_draft == min(SETTINGS.max_checks, int(SETTINGS.draft_cap // MOST))
    assert found.draft_most <= SETTINGS.draft_cap
    assert found.draft_expected <= found.draft_most
    assert found.drafts_per_day == int(SETTINGS.day_cap // found.draft_most)


def test_settings_that_make_no_sense_are_refused() -> None:
    for bad in (
        {"per_turn": 0},
        {"min_chance": 1.0},
        {"draft_cap": Decimal("-1")},
        {"draft_cap": Decimal("5"), "day_cap": Decimal("2")},
        {"limits": Usage(60_000, 1_500, 0)},
        {"timeout_seconds": 0},
        {"lookback_days": 0},
    ):
        with pytest.raises(ValueError, match=r"must|caps|chance|search"):
            LiveSettings(**bad)


# --------------------------------------------------------------------- the caps


@dataclass
class Clock:
    now: datetime = NOW

    def __call__(self) -> datetime:
        return self.now


def test_a_draft_cannot_spend_past_its_cap_or_its_count() -> None:
    budget = LiveBudget(SETTINGS)
    holds = []
    for _ in range(20):
        try:
            holds.append(budget.reserve("d1", MOST, "news", who="u1"))
        except BudgetExceededError:
            break
    assert len(holds) == estimate_live(SETTINGS, LIST_PRICES).checks_per_draft
    assert MOST * len(holds) <= SETTINGS.draft_cap
    # Settled cheaply, the count still holds.
    for hold in holds:
        budget.settle(hold, Decimal("0"))
    roomy = LiveBudget(replace(SETTINGS, max_checks=2))
    roomy.reserve("d2", Decimal("0"), "news", who="u1")
    roomy.reserve("d2", Decimal("0"), "news", who="u1")
    with pytest.raises(BudgetExceededError, match="its 2 checks"):
        roomy.reserve("d2", Decimal("0"), "news", who="u1")


def test_the_days_cap_holds_across_drafts_and_the_month_across_days(tmp_path: Path) -> None:
    clock = Clock()
    caps = replace(
        SETTINGS,
        draft_cap=Decimal("0.05"),
        account_day_cap=Decimal("0.10"),
        day_cap=Decimal("0.10"),
        month_cap=Decimal("0.15"),
    )
    budget = LiveBudget(caps, spend_file=tmp_path / "spend.json", clock=clock)
    spent = Decimal(0)
    for draft in range(20):
        try:
            hold = budget.reserve(f"d{draft}", MOST, "news", who="u1")
        except BudgetExceededError:
            continue
        budget.settle(hold, None)  # unknown cost: charged in full
        spent += MOST
    assert spent <= caps.day_cap
    assert budget.spent_today == spent
    clock.now += timedelta(days=1)
    assert budget.spent_today == 0
    month = spent
    for draft in range(20):
        try:
            budget.settle(budget.reserve(f"e{draft}", MOST, "news", who="u1"), None)
            month += MOST
        except BudgetExceededError:
            pass
    assert month <= caps.month_cap
    assert budget.spent_this_month == month


def test_a_restart_or_a_crash_does_not_reset_the_spend(tmp_path: Path) -> None:
    spend = tmp_path / "spend.json"
    budget = LiveBudget(SETTINGS, spend_file=spend, clock=Clock())
    budget.reserve("d1", MOST, "news", who="u1")  # out when the process dies
    settled = budget.reserve("d2", MOST, "news", who="u1")
    budget.settle(settled, Decimal("0.01"))
    again = LiveBudget(SETTINGS, spend_file=spend, clock=Clock())
    # The call that was out counts in full; the settled one at what it cost.
    assert again.spent_today == MOST + Decimal("0.01")
    assert again.spent_this_month == MOST + Decimal("0.01")


@pytest.mark.parametrize("content", ["{", "[1]", '{"2027-08-20": "-1"}', '{"x": "nan?"}'])
def test_a_spend_file_that_is_not_right_stops_everything(tmp_path: Path, content: str) -> None:
    spend = tmp_path / "spend.json"
    spend.write_text(content, encoding="utf-8")
    with pytest.raises(SpendFileError):
        LiveBudget(SETTINGS, spend_file=spend, clock=Clock())


def test_a_spend_that_cannot_be_written_reserves_nothing(tmp_path: Path) -> None:
    spend = tmp_path / "spend.json"
    budget = LiveBudget(SETTINGS, spend_file=spend, clock=Clock())
    spend.mkdir()  # a folder where the file goes: it can't be replaced
    with pytest.raises(SpendFileError):
        budget.reserve("d1", MOST, "news", who="u1")
    assert budget.spent_today == 0
    assert budget.checks_left("d1") == SETTINGS.max_checks


def test_one_account_cannot_use_the_whole_day() -> None:
    """Draft after draft, one account stops at its own day cap; another account still
    gets checks that day, and all of them together stay under the day's cap."""
    budget = LiveBudget(SETTINGS, clock=Clock())
    mine = Decimal(0)
    for draft in range(40):
        try:
            budget.settle(budget.reserve(f"d{draft}", MOST, "news", who="account:1"), None)
        except BudgetExceededError:
            continue
        mine += MOST
    assert mine <= SETTINGS.account_day_cap
    assert mine > SETTINGS.account_day_cap - MOST  # it got to use its share
    assert budget.spent_by("account:1") == mine
    # Another account (or a signed-out address) still has its own share.
    budget.settle(budget.reserve("other", MOST, "news", who="account:2"), None)
    budget.settle(budget.reserve("anon", MOST, "news", who="203.0.113.7"), None)
    assert budget.spent_by("account:2") == MOST
    assert budget.spent_today == mine + 2 * MOST <= SETTINGS.day_cap


def test_a_refused_account_reserves_nothing_anywhere() -> None:
    caps = replace(SETTINGS, draft_cap=MOST, account_day_cap=MOST)
    budget = LiveBudget(caps, clock=Clock())
    budget.reserve("d1", MOST, "news", who="account:1")
    with pytest.raises(BudgetExceededError):
        budget.reserve("d2", MOST, "news", who="account:1")
    assert budget.spent_today == MOST  # the refused check holds no day money
    assert budget.checks_left("d2") == caps.max_checks  # nor one of the draft's checks


def test_an_accounts_day_survives_a_restart_and_ends_with_the_day(tmp_path: Path) -> None:
    spend = tmp_path / "spend.json"
    clock = Clock()
    budget = LiveBudget(SETTINGS, spend_file=spend, clock=clock)
    budget.reserve("d1", MOST, "news", who="account:42")  # out when the process dies
    budget.settle(budget.reserve("d2", MOST, "news", who="account:42"), Decimal("0.01"))
    saved = json.loads(spend.read_text(encoding="utf-8"))
    # Kept under a hash: the file names no account.
    tag = budget.account_tag("account:42")
    assert set(saved) == {"2027-08-20", "2027-08", "2027-08-20/" + tag}
    assert "account" not in json.dumps(saved)
    # Keyed with a random secret kept beside it: not the plain hash of the key.
    assert tag != hashlib.sha256(b"account:42").hexdigest()[:16]
    assert (tmp_path / "spend.json.salt").stat().st_size == 32
    again = LiveBudget(SETTINGS, spend_file=spend, clock=clock)
    assert again.account_tag("account:42") == tag  # the same key after a restart
    assert again.spent_by("account:42") == MOST + Decimal("0.01")
    assert again.spent_by("account:7") == 0
    clock.now += timedelta(days=1)
    assert again.spent_by("account:42") == 0
    again.settle(again.reserve("d3", MOST, "news", who="account:42"), None)
    after = LiveBudget(SETTINGS, spend_file=spend, clock=clock)
    assert after.spent_by("account:42") == MOST  # yesterday's spend is not read back


def test_an_accounts_spend_counts_checks_still_out() -> None:
    budget = LiveBudget(SETTINGS, clock=Clock())
    first = budget.reserve("d1", MOST, "news", who="account:1")
    second = budget.reserve("d1", MOST, "news", who="account:1")
    assert budget.spent_by("account:1") == 2 * MOST  # both out, both counted
    budget.settle(first, Decimal("0.01"))
    assert budget.spent_by("account:1") == MOST + Decimal("0.01")
    budget.settle(second, None)  # unknown cost: its whole reservation
    assert budget.spent_by("account:1") == Decimal("0.01") + MOST


def test_a_spend_folder_that_is_gone_stops_everything(tmp_path: Path) -> None:
    with pytest.raises(SpendFileError, match="key"):
        LiveBudget(SETTINGS, spend_file=tmp_path / "gone" / "spend.json", clock=Clock())


@pytest.mark.parametrize("content", [b"", b"short", bytes(33)])
def test_a_spend_key_file_that_is_not_right_stops_everything(
    tmp_path: Path, content: bytes
) -> None:
    (tmp_path / "spend.json.salt").write_bytes(content)
    with pytest.raises(SpendFileError, match="key"):
        LiveBudget(SETTINGS, spend_file=tmp_path / "spend.json", clock=Clock())


def test_a_check_out_over_midnight_settles_on_its_own_day() -> None:
    clock = Clock()
    budget = LiveBudget(SETTINGS, clock=clock)
    hold = budget.reserve("d1", MOST, "news", who="account:1")
    clock.now += timedelta(days=1)
    budget.settle(hold, None)
    assert budget.spent_by("account:1") == 0


@pytest.mark.parametrize(
    ("draft", "account", "day"),
    [("0.60", "0.50", "2"), ("0.25", "3", "2"), ("0.25", "-1", "2")],
)
def test_the_account_cap_sits_between_the_draft_and_the_day(
    draft: str, account: str, day: str
) -> None:
    with pytest.raises(ValueError, match="caps"):
        replace(
            SETTINGS,
            draft_cap=Decimal(draft),
            account_day_cap=Decimal(account),
            day_cap=Decimal(day),
        )


def test_no_mix_of_outcomes_passes_a_cap() -> None:
    """Random drafts, random costs (known or unknown): what is charged never passes
    the day's cap nor a draft's."""
    rng = random.Random(307)  # noqa: S311 - a test's made-up outcomes
    caps = replace(SETTINGS, day_cap=Decimal("1.00"), month_cap=Decimal("1.00"))
    for _ in range(30):
        budget = LiveBudget(caps, clock=Clock())
        per_draft: dict[str, Decimal] = {}
        for _ in range(300):
            draft = f"d{rng.randrange(12)}"
            try:
                hold = budget.reserve(draft, MOST, "news", who="u1")
            except BudgetExceededError:
                continue
            roll = rng.random()
            actual = None if roll < 0.3 else MOST * Decimal(str(round(rng.random(), 3)))
            budget.settle(hold, actual)
            per_draft[draft] = per_draft.get(draft, Decimal(0)) + (actual or MOST)
        assert budget.spent_today <= caps.day_cap
        assert all(amount <= caps.draft_cap for amount in per_draft.values())


# ------------------------------------------------------------------- the service


Answer = Callable[[ModelRequest], Awaitable[ModelReply]]


@dataclass
class Model:
    """Stands in for the model: answers with ``answer``, after ``delay`` seconds."""

    answer: Answer | None = None
    delay: float = 0.0
    asked: list[ModelRequest] = field(default_factory=list)

    async def complete(self, request: ModelRequest) -> ModelReply:
        self.asked.append(request)
        await asyncio.sleep(self.delay)
        if self.answer is not None:
            return await self.answer(request)
        return reply()


def checks(model: Model | None, settings: LiveSettings = SETTINGS, **kw: Any) -> NewsChecks:
    budget = LiveBudget(settings, clock=Clock())
    return NewsChecks(model, settings, budget, LIST_PRICES, clock=Clock(), **kw)


async def settle(service: NewsChecks) -> None:
    for _ in range(200):
        if service.out == 0:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("checks still out")


async def test_a_check_finds_news_and_says_so(tmp_path: Path) -> None:
    model = Model()
    service = checks(model, log_file=tmp_path / "findings.jsonl")
    started = service.observe("sleeper:d1", advice(option(1, 0.6), option(2, 0.3)), "u1")
    assert started == 2
    await settle(service)
    found = service.flags("sleeper:d1")
    assert found.version == 2
    assert {flag.player_id for flag in found.flags} == {"sleeper:1", "sleeper:2"}
    assert service.flags("espn:d1") is NO_DRAFT_NEWS
    assert all(request.limits == CHECK_LIMITS for request in model.asked)
    lines = [json.loads(line) for line in (tmp_path / "findings.jsonl").read_text().splitlines()]
    assert [line["outcome"] for line in lines] == ["ok", "ok"]
    assert all(line["costKnown"] for line in lines)
    assert lines[0]["finding"]["kind"] == "injury"
    # The same players are not checked again in this draft.
    assert service.observe("sleeper:d1", advice(option(1, 0.6), option(2, 0.3)), "u1") == 0


async def test_the_findings_log_never_holds_a_draft_id(tmp_path: Path) -> None:
    """Data audit (December 2026): the log on the volume names a draft by a keyed tag,
    the same for its every line in one run, never by its Sleeper id (a made-up one)."""
    service = checks(Model(), log_file=tmp_path / "findings.jsonl")
    draft_id = "1180123456789012345"
    service.observe(f"sleeper:{draft_id}", advice(option(1, 0.6), option(2, 0.3)), "u1")
    await settle(service)
    text = (tmp_path / "findings.jsonl").read_text()
    assert draft_id not in text
    tags = [json.loads(line)["draft"] for line in text.splitlines()]
    # One tag for the draft's two checks, so its lines still read together.
    assert tags == [service.draft_tag(f"sleeper:{draft_id}")] * 2
    assert tags[0].startswith("sleeper:")
    # Another run of the server tags the same draft differently.
    assert checks(Model()).draft_tag(f"sleeper:{draft_id}") not in tags


async def test_advice_never_waits_for_a_slow_check() -> None:
    model = Model(delay=30.0)
    service = checks(model)
    loop = asyncio.get_running_loop()
    began = loop.time()
    for turn in range(5):
        service.observe("d1", advice(option(turn * 2 + 1, 0.5), option(turn * 2 + 2, 0.4)), "u1")
    assert loop.time() - began < 0.05
    assert service.out == SETTINGS.concurrency  # no more out at once than allowed
    await service.close()


async def test_a_check_that_times_out_is_dropped_and_charged_in_full() -> None:
    settings = replace(SETTINGS, timeout_seconds=0.05)
    service = checks(Model(delay=5.0), settings)
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert service.flags("d1") is NO_DRAFT_NEWS
    assert service._budget is not None
    assert service._budget.spent_today == MOST


async def test_shutting_down_charges_checks_out_in_full() -> None:
    service = checks(Model(delay=5.0))
    service.observe("d1", advice(option(1, 0.9), option(2, 0.8)), "u1")
    await asyncio.sleep(0)
    await service.close()
    assert service._budget is not None
    assert service._budget.spent_today == 2 * MOST


@pytest.mark.parametrize(
    ("error", "charged"),
    [
        (ModelCallError("timed out at the API"), MOST),  # unknown cost
        (ModelCallError("refused", usage=Usage(0, 0, 0), retry=False), Decimal(0)),
        (
            ModelCallError("cut", usage=USED),
            LIST_PRICES.cost(SETTINGS.model, USED),
        ),
        (RuntimeError("a fault"), MOST),
    ],
)
async def test_a_failed_check_is_charged_what_it_may_have_cost(
    error: Exception, charged: Decimal
) -> None:
    async def fail(request: ModelRequest) -> ModelReply:
        raise error

    service = checks(Model(fail))
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert service._budget is not None
    assert service._budget.spent_today == charged
    assert service.on


async def test_an_unusable_reply_is_paid_for_and_flags_nothing() -> None:
    async def bad(request: ModelRequest) -> ModelReply:
        return reply(reply_text(evidence=["https://not-searched.example/"]))

    service = checks(Model(bad))
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert service.flags("d1") is NO_DRAFT_NEWS
    assert service._budget is not None
    assert service._budget.spent_today == LIST_PRICES.cost(SETTINGS.model, USED)


async def test_a_check_over_its_limits_stops_all_checks() -> None:
    async def greedy(request: ModelRequest) -> ModelReply:
        return ModelReply(text=reply_text(), usage=Usage(500_000, 500, 2), sources=(LINK,))

    service = checks(Model(greedy))
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert not service.on
    assert service.halted is not None
    assert service.observe("d2", advice(option(3, 0.9)), "u1") == 0


async def test_the_caps_stop_checks_without_stopping_the_service() -> None:
    settings = replace(SETTINGS, max_checks=3, per_turn=3, concurrency=10)
    model = Model()
    service = checks(model, settings)
    service.observe("d1", advice(*(option(n, 0.5 - n / 100) for n in range(1, 9))), "u1")
    await settle(service)
    assert len(model.asked) == 3
    assert service.observe("d1", advice(option(20, 0.9)), "u1") == 0
    assert service.observe("d2", advice(option(20, 0.9)), "u1") == 1
    assert service.on
    await settle(service)


async def test_off_without_a_model_and_never_raises() -> None:
    off = NewsChecks(None, SETTINGS, None, LIST_PRICES)
    assert not off.on
    assert off.observe("d1", advice(option(1, 0.9)), "u1") == 0
    service = checks(Model())
    assert service.observe("d1", object(), "u1") == 0  # type: ignore[arg-type]


async def test_a_spend_file_that_breaks_stops_the_checks(tmp_path: Path) -> None:
    folder = tmp_path / "news"
    folder.mkdir()
    budget = LiveBudget(SETTINGS, spend_file=folder / "spend.json", clock=Clock())
    service = NewsChecks(Model(), SETTINGS, budget, LIST_PRICES, clock=Clock())
    folder.rename(tmp_path / "moved")  # the file can't be written any more
    assert service.observe("d1", advice(option(1, 0.9)), "u1") == 0
    assert service.halted is not None


async def test_a_findings_log_that_cannot_be_written_is_only_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service = checks(Model(), log_file=tmp_path / "missing" / "findings.jsonl")
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert service.flags("d1").version == 1
    assert "findings log could not be written" in caplog.text


async def test_a_large_findings_log_is_moved_aside(tmp_path: Path) -> None:
    log_file = tmp_path / "findings.jsonl"
    log_file.write_text("x" * (news_module.MAX_LOG_BYTES + 1), encoding="utf-8")
    service = checks(Model(), log_file=log_file)
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert (tmp_path / "findings.jsonl.1").exists()
    assert len(log_file.read_text().splitlines()) == 1


def test_a_model_without_a_price_is_refused() -> None:
    with pytest.raises(LookupError):
        NewsChecks(None, replace(SETTINGS, model="made-up"), None, LIST_PRICES)


# -------------------------------------------------------------- the server switch


def test_off_unless_turned_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-key")
    assert checks_from_settings(Settings(environment="test")) is None


@pytest.mark.parametrize("missing", ["dir", "key"])
def test_on_without_a_folder_or_a_key_stays_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    if missing == "key":
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-key")
    folder = None if missing == "dir" else tmp_path
    settings = Settings(environment="test", live_news=True, live_news_dir=folder)
    assert checks_from_settings(settings, today=date(2026, 12, 20)) is None


def test_on_with_both_and_the_key_is_never_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "sk-ant-api03-SECRETSECRETSECRET"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    caplog.set_level(logging.DEBUG)
    settings = Settings(
        environment="test",
        live_news=True,
        live_news_dir=tmp_path / "news",
        live_news_draft_cap=Decimal("0.10"),
        live_news_account_day_cap=Decimal("0.30"),
    )
    assert checks_from_settings(settings, today=date(2027, 8, 1)) is None  # stale prices
    service = checks_from_settings(settings, today=date(2026, 12, 20))
    assert service is not None
    assert service.on
    assert service.settings.draft_cap == Decimal("0.10")
    assert service.settings.account_day_cap == Decimal("0.30")
    assert "ON" in caplog.text
    assert secret not in caplog.text


def test_caps_that_do_not_grow_keep_it_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-key")
    settings = Settings(
        environment="test",
        live_news=True,
        live_news_dir=tmp_path,
        live_news_draft_cap=Decimal("3"),
        live_news_day_cap=Decimal("1"),
    )
    assert checks_from_settings(settings, today=date(2026, 12, 20)) is None


# ---------------------------------------------------- the guards, each pinned (review L1)


@pytest.mark.parametrize(
    ("change", "ok"),
    [
        ({"per_turn": 1}, True),
        ({"per_turn": 0}, False),
        ({"max_checks": 1}, True),
        ({"max_checks": 0}, False),
        ({"concurrency": 1}, True),
        ({"concurrency": 0}, False),
        ({"min_chance": 0.0}, True),
        ({"min_chance": -0.01}, False),
        ({"min_chance": 0.99}, True),
        ({"min_chance": 1.0}, False),
        ({"timeout_seconds": 600}, True),
        ({"timeout_seconds": 600.5}, False),
        ({"timeout_seconds": 0.001}, True),
        ({"timeout_seconds": 0}, False),
        ({"lookback_days": 1}, True),
        ({"lookback_days": 30}, True),
        ({"lookback_days": 31}, False),
        ({"max_drafts": 1}, True),
        ({"max_drafts": 0}, False),
        (
            {
                "draft_cap": Decimal(0),
                "account_day_cap": Decimal(0),
                "day_cap": Decimal(0),
                "month_cap": Decimal(0),
            },
            True,
        ),
        ({"draft_cap": Decimal(-1)}, False),
        ({"month_cap": Decimal("NaN")}, False),
        ({"month_cap": Decimal("Infinity")}, False),
        ({"draft_cap": Decimal(2), "account_day_cap": Decimal(2), "day_cap": Decimal(2)}, True),
        ({"account_day_cap": Decimal("0.25")}, True),  # equal caps grow
        ({"account_day_cap": Decimal("0.24")}, False),  # under a draft's
        ({"account_day_cap": Decimal("2.01")}, False),  # over the day's
        ({"day_cap": Decimal(20), "month_cap": Decimal(20)}, True),
        ({"draft_cap": Decimal("2.01")}, False),  # over the day's
        ({"day_cap": Decimal("20.01")}, False),  # over the month's
        ({"expected": Usage(100_001, 600, 2)}, False),  # expected past the limits
    ],
)
def test_every_settings_bound(change: dict[str, Any], ok: bool) -> None:
    if ok:
        LiveSettings(**change)
    else:
        with pytest.raises(ValueError, match=r"must|caps|chance|search"):
            LiveSettings(**change)


def test_eight_checks_at_their_most_fit_the_draft_cap() -> None:
    # Review M1: two searches can read 35K-70K input, so the limit sits at Haiku's
    # long-prompt step and the draft cap still holds all eight.
    found = estimate_live(SETTINGS, LIST_PRICES)
    assert SETTINGS.limits.input_tokens == 100_000
    assert found.checks_per_draft == 8
    assert found.draft_most == Decimal("0.24600")


def test_a_check_reading_70k_is_within_its_limits_and_its_reservation() -> None:
    used = Usage(70_000, 900, 2)
    assert used.within(SETTINGS.limits)
    assert LIST_PRICES.cost(SETTINGS.model, used) <= MOST


def test_a_chance_right_at_the_least_is_checked() -> None:
    found = pick_targets((option(1, 0.05), option(2, 0.0499)), skip=(), count=5, min_chance=0.05)
    assert [one.player_id for one in found] == ["sleeper:1"]


@pytest.mark.parametrize(
    ("evidence", "refused"),
    [
        ({"a": LINK}, True),
        ([LINK] * 50, False),
        ([LINK] * 51, True),
    ],
)
def test_evidence_must_be_a_short_list(evidence: object, refused: bool) -> None:
    text = reply_text(evidence=evidence)
    if refused:
        with pytest.raises(ReplyError, match="list of links"):
            parse_news(reply(text), target(), NOW)
    else:
        assert parse_news(reply(text), target(), NOW).links == (LINK,)


def test_the_reply_length_cap_is_exact() -> None:
    body = reply_text()
    fits = " " * (60_000 - len(body)) + body
    assert parse_news(reply(fits), target(), NOW).flagged
    with pytest.raises(ReplyError, match="too long"):
        parse_news(reply(" " + fits), target(), NOW)


def test_the_finding_must_sit_in_the_replys_last_4000_characters() -> None:
    def ending_in_object_of(size: int) -> str:
        base = reply_text(summary="")
        pad = size - len(json.dumps(json.loads(base[base.index("{") :])))
        return reply_text(summary="s" * pad)

    exact = ending_in_object_of(4000)
    assert len(exact) - exact.index("{") == 4000
    assert parse_news(reply(exact), target(), NOW).flagged
    with pytest.raises(ReplyError, match="does not end with a JSON object"):
        parse_news(reply(ending_in_object_of(4001)), target(), NOW)


def test_the_estimate_with_free_checks_does_not_divide_by_nothing() -> None:
    free = PriceList(
        models={SETTINGS.model: ModelPrice(input=Decimal(0), output=Decimal(0))},
        search=Decimal(0),
        as_of=date(2026, 12, 11),
        source="made up for tests",
    )
    found = estimate_live(SETTINGS, free)
    assert (found.check_most, found.checks_per_draft, found.drafts_per_day) == (Decimal(0), 8, 0)


def test_a_spend_file_that_exists_but_cannot_be_read_stops_everything(tmp_path: Path) -> None:
    spend = tmp_path / "spend.json"
    spend.mkdir()  # reading it fails with an error other than "not found"
    with pytest.raises(SpendFileError, match="can't be read"):
        LiveBudget(SETTINGS, spend_file=spend, clock=Clock())


@pytest.mark.parametrize(
    ("amount", "refused"),
    [("-0.01", True), ("NaN", True), ("Infinity", True), ("0", False), ("1.5", False)],
)
def test_a_spend_file_amount_must_be_a_plain_amount(
    tmp_path: Path, amount: str, refused: bool
) -> None:
    spend = tmp_path / "spend.json"
    spend.write_text(json.dumps({"2027-08-20": amount}), encoding="utf-8")
    if refused:
        with pytest.raises(SpendFileError):
            LiveBudget(SETTINGS, spend_file=spend, clock=Clock())
    else:
        budget = LiveBudget(SETTINGS, spend_file=spend, clock=Clock())
        assert budget.spent_today == Decimal(amount)


def test_the_oldest_draft_is_forgotten_first_and_only_past_the_limit() -> None:
    budget = LiveBudget(replace(SETTINGS, max_drafts=2), clock=Clock())
    budget.reserve("d1", Decimal(0), "news", who="u1")
    budget.reserve("d2", Decimal(0), "news", who="u1")
    # Two drafts and a limit of two: both remembered.
    assert (budget.checks_left("d1"), budget.checks_left("d2")) == (7, 7)
    budget.reserve("d1", Decimal(0), "news", who="u1")  # d1 is now the newest
    budget.reserve("d3", Decimal(0), "news", who="u1")  # d2, the oldest, goes
    assert budget.checks_left("d2") == 8
    assert (budget.checks_left("d1"), budget.checks_left("d3")) == (6, 7)


def test_a_new_month_starts_its_own_spend(tmp_path: Path) -> None:
    clock = Clock(datetime(2027, 8, 31, 23, 0, tzinfo=UTC))
    spend = tmp_path / "spend.json"
    budget = LiveBudget(SETTINGS, spend_file=spend, clock=clock)
    budget.settle(budget.reserve("d1", MOST, "news", who="u1"), None)
    assert budget.spent_this_month == MOST
    clock.now = datetime(2027, 9, 1, 1, 0, tzinfo=UTC)
    assert (budget.spent_today, budget.spent_this_month) == (Decimal(0), Decimal(0))
    budget.settle(budget.reserve("d2", MOST, "news", who="u1"), Decimal("0.01"))
    saved = json.loads(spend.read_text())
    assert saved == {
        "2027-09-01": "0.01",
        "2027-09": "0.01",
        "2027-09-01/" + budget.account_tag("u1"): "0.01",
    }
    again = LiveBudget(SETTINGS, spend_file=spend, clock=clock)
    assert again.spent_this_month == Decimal("0.01")


def test_a_settle_that_cannot_write_is_a_warning_and_the_next_reserve_stops(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folder = tmp_path / "news"
    folder.mkdir()
    budget = LiveBudget(SETTINGS, spend_file=folder / "spend.json", clock=Clock())
    hold = budget.reserve("d1", MOST, "news", who="u1")
    folder.rename(tmp_path / "moved")
    budget.settle(hold, Decimal("0.01"))
    assert "could not be written down" in caplog.text
    assert budget.spent_today == Decimal("0.01")
    with pytest.raises(SpendFileError):
        budget.reserve("d1", MOST, "news", who="u1")


# ------------------------------------------- the service's guards, pinned (review L1)


async def test_close_leaves_every_check_cancelled() -> None:
    service = checks(Model(delay=30.0))
    service.observe("d1", advice(option(1, 0.9), option(2, 0.8)), "u1")
    await asyncio.sleep(0)
    out = set(service._tasks)
    assert len(out) == 2
    await service.close()
    assert all(task.cancelled() for task in out)
    assert service.out == 0


async def test_a_check_costing_exactly_its_reservation_does_not_stop_the_checks() -> None:
    async def all_of_it(request: ModelRequest) -> ModelReply:
        return ModelReply(text=reply_text(), usage=request.limits, sources=(LINK,))

    service = checks(Model(all_of_it))
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert service._budget is not None
    assert service._budget.spent_today == MOST
    assert service.on


async def test_the_oldest_draft_s_news_is_forgotten_first() -> None:
    settings = replace(SETTINGS, max_drafts=2, concurrency=10)
    service = checks(Model(), settings)
    service.observe("d1", advice(option(1, 0.9)), "u1")
    service.observe("d2", advice(option(2, 0.9)), "u1")
    await settle(service)
    assert service.flags("d1").version == service.flags("d2").version == 1
    service.observe("d1", advice(option(3, 0.9)), "u1")  # d1 is now the newest
    service.observe("d3", advice(option(4, 0.9)), "u1")  # d2, the oldest, goes
    await settle(service)
    assert service.flags("d2") is NO_DRAFT_NEWS
    assert service.flags("d1").version == 2
    assert service.flags("d3").version == 1


async def test_an_unknown_cost_is_logged_as_the_whole_reservation(tmp_path: Path) -> None:
    log_file = tmp_path / "findings.jsonl"
    service = checks(Model(delay=5.0), replace(SETTINGS, timeout_seconds=0.05), log_file=log_file)
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    (line,) = [json.loads(one) for one in log_file.read_text().splitlines()]
    assert (line["outcome"], line["cost"], line["costKnown"]) == ("timed out", str(MOST), False)
    assert line["finding"] is None


async def test_a_findings_log_right_at_its_limit_is_not_moved(tmp_path: Path) -> None:
    log_file = tmp_path / "findings.jsonl"
    log_file.write_text("x" * news_module.MAX_LOG_BYTES, encoding="utf-8")
    service = checks(Model(), log_file=log_file)
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert not (tmp_path / "findings.jsonl.1").exists()


async def test_stopping_says_so(caplog: pytest.LogCaptureFixture) -> None:
    async def greedy(request: ModelRequest) -> ModelReply:
        return ModelReply(text=reply_text(), usage=Usage(500_000, 500, 2), sources=(LINK,))

    service = checks(Model(greedy))
    service.observe("d1", advice(option(1, 0.9)), "u1")
    await settle(service)
    assert "live news: stopped (a check" in caplog.text


@pytest.mark.parametrize(("days", "on"), [(45, True), (46, False)])
def test_the_price_list_may_be_45_days_old_and_no_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, days: int, on: bool
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-key")
    settings = Settings(environment="test", live_news=True, live_news_dir=tmp_path)
    today = LIST_PRICES.as_of + timedelta(days=days)
    assert (checks_from_settings(settings, today=today) is not None) is on
