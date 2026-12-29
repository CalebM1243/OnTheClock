"""Claude's week recaps (story/writer.py) against a fake API: nothing here reaches a model
or costs anything. The money: nothing is written when off, every request fits the caps or
is not sent, an unknown cost is charged in full, and a week is written once."""

# ruff: noqa: ASYNC240  (tests look at the files a writing leaves)
from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest

from ontheclock.config import Settings
from ontheclock.research.costs import LIST_PRICES
from ontheclock.research.live import LiveBudget, LiveSettings
from ontheclock.rivalry.compute import Game
from ontheclock.story.facts import Series, WeekFacts, story_of, with_history
from ontheclock.story.writer import (
    LIMITS,
    PAUSE,
    Ask,
    StoryWriter,
    Written,
    writer_from_settings,
)
from tests.anthropic_fake import Answer, FakeApi, failure, message
from tests.unit.story_helpers import league

MODEL = "claude-haiku-5-5"
CEILING = LIST_PRICES.ceiling(MODEL, LIMITS)


def facts(number: int = 5, seed: int = 3) -> WeekFacts:
    made = league(seed)
    book = story_of(
        made.data, made.schedule, made.names, {2: "Gridiron Goats"}, season=2026,
        finished_through=6,
    )  # fmt: skip
    return book.weeks[number]


def reply(body: dict[str, Any] | None = None, *, bad: tuple[int, ...] = ()) -> str:
    """What a well-behaved model would write for the sheet it was sent."""
    assert body is not None
    text = body["messages"][0]["content"]
    sheet = json.loads(text.split("The fact sheet:\n")[1])
    games = [
        {
            "game": g["game"],
            "headline": f"{g['winner']['team']} get there",
            "text": f"{g['winner']['team']} scored {g['winner']['points']}."
            if g["game"] not in bad
            else "They won it on Monday night.",
        }
        for g in sheet["games"]
    ]
    lead = sheet["games"][0]["winner"]["team"]
    return json.dumps(
        {"headline": f"{lead} lead the way", "games": games, "watch": "", "chat": f"{lead} won."}
    )


def good(body: dict[str, Any]) -> dict[str, Any]:
    return message(reply(body), used=(5000, 1000, 0))


def one_bad_game(body: dict[str, Any]) -> dict[str, Any]:
    return message(reply(body, bad=(1,)), used=(5000, 1000, 0))


def make(
    tmp_path: Path, *answers: Answer, counted: int = 5000, **caps: Any
) -> tuple[StoryWriter, FakeApi, LiveBudget]:
    api = FakeApi(*answers, counted=counted)
    budget = LiveBudget(LiveSettings(model=MODEL, **caps), spend_file=tmp_path / "spend.json")
    return StoryWriter(api.sdk(), budget, LIST_PRICES, tmp_path, model=MODEL), api, budget


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


def ask(who: str = "account:1", **changes: Any) -> Ask:
    values: dict[str, Any] = {
        "platform": "sleeper", "league_id": "123", "facts": facts(), "style": "roast", "who": who,
    }  # fmt: skip
    return Ask(**{**values, **changes})


async def written(writer: StoryWriter, wanted: Ask) -> Written:
    assert writer.write(wanted).state == "writing"
    await asyncio.gather(*writer._tasks)
    return writer.read(wanted)


async def test_a_week_is_written_once_with_the_names_filled_in(tmp_path: Path) -> None:
    writer, api, budget = make(tmp_path, good)
    wanted = ask()
    assert writer.read(wanted).state == "none"
    found = await written(writer, wanted)
    assert found.state == "ready"
    assert len(found.games) == 4
    assert "[T" not in json.dumps([found.headline, found.games, found.chat])
    assert "Gridiron Goats" in json.dumps(found.games)
    assert found.watch is None
    (sent,) = api.sent
    assert sent["max_tokens"] == LIMITS.output_tokens
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert "tools" not in sent
    assert "thinking" not in sent
    assert "temperature" not in sent
    assert "Gridiron Goats" not in json.dumps(api.sent + api.counts)
    cost = Decimal("0.001")  # 5,000 in and 1,000 out on Haiku
    assert budget.spent_today == cost
    # Nobody writes it again: not this server, not one started afterwards.
    assert writer.write(ask(who="account:2")).state == "ready"
    again, other, after = make(tmp_path)
    assert again.write(wanted).state == "ready"
    assert other.sent == []
    assert after.spent_today == cost
    assert "Gridiron Goats" not in "".join(p.read_text() for p in tmp_path.glob("sleeper-*"))


async def test_a_game_that_fails_the_check_is_written_again_once(tmp_path: Path) -> None:
    writer, api, _ = make(tmp_path, one_bad_game, good)
    found = await written(writer, ask())
    assert found.state == "ready"
    assert len(found.games) == 4
    again = api.sent[1]["messages"]
    assert [m["role"] for m in again] == ["user", "assistant", "user"]
    assert "Monday" in again[2]["content"]
    assert "game 1" in again[2]["content"]


async def test_a_game_that_fails_twice_keeps_its_built_in_text(tmp_path: Path) -> None:
    def still_bad(body: dict[str, Any]) -> dict[str, Any]:
        return message(reply(body, bad=(1,)))

    writer, api, _ = make(tmp_path, one_bad_game, still_bad)
    found = await written(writer, ask())
    assert [i for i, _h, _t in found.games] == [0, 2, 3]
    assert len(api.sent) == 2


@pytest.mark.parametrize(
    "answer",
    [
        message("no", stop="refusal", used=(5000, 10, 0)),
        message("{", stop="max_tokens", used=(5000, 8000, 0)),
        message("not json", used=(5000, 10, 0)),
        message("[1]", used=(5000, 10, 0)),
    ],
)
async def test_a_reply_that_cant_be_used_is_paid_for_and_not_retried(
    tmp_path: Path, answer: dict[str, Any]
) -> None:
    writer, api, budget = make(tmp_path, answer)
    assert (await written(writer, ask())).state == "failed"
    assert Decimal(0) < budget.spent_today <= CEILING
    assert writer.write(ask()).state == "failed"
    assert len(api.sent) == 1


@pytest.mark.parametrize(
    ("answer", "charged"),
    [
        (httpx2.ReadTimeout("slow"), CEILING),
        (failure(500), CEILING),
    ],
)
async def test_an_unknown_cost_is_charged_in_full(
    tmp_path: Path, answer: Answer, charged: Decimal
) -> None:
    writer, api, budget = make(tmp_path, answer)
    assert (await written(writer, ask())).state == "failed"
    assert budget.spent_today == charged
    assert len(api.sent) == 1  # the SDK never retries on its own


async def test_a_week_too_long_to_send_costs_nothing(tmp_path: Path) -> None:
    writer, api, budget = make(tmp_path, counted=LIMITS.input_tokens + 1)
    assert (await written(writer, ask())).state == "failed"
    assert api.sent == []
    assert budget.spent_today == 0


class Hanging(FakeApi):
    """Counts the prompt, then never answers."""

    async def handle(self, request: httpx2.Request) -> httpx2.Response:  # type: ignore[override]
        if request.url.path == "/v1/messages":
            await asyncio.sleep(3600)
        return super().handle(request)


@pytest.mark.parametrize("turns", [0, 20])
async def test_shutting_down_charges_what_was_under_way(tmp_path: Path, turns: int) -> None:
    budget = LiveBudget(LiveSettings(model=MODEL), spend_file=tmp_path / "spend.json")
    writer = StoryWriter(Hanging().sdk(), budget, LIST_PRICES, tmp_path, model=MODEL)
    assert writer.write(ask()).state == "writing"
    assert budget.spent_today == CEILING  # reserved before anything is sent
    for _ in range(turns):  # 0: closed before the writing has even started
        await asyncio.sleep(0.001)
    await writer.close()
    assert budget.spent_today == CEILING
    assert writer.read(ask()).state == "failed"


async def test_no_cap_is_ever_passed(tmp_path: Path) -> None:
    low = CEILING / 2
    writer, api, _ = make(tmp_path, draft_cap=low, account_day_cap=low, day_cap=low, month_cap=low)
    assert writer.write(ask()).state == "limit"
    assert api.sent == []
    assert list(tmp_path.glob("sleeper-*")) == []


async def test_both_styles_share_the_league_weeks_cap_over_a_restart(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good)
    await written(writer, ask())
    cap = CEILING + Decimal("0.0001")  # room for one request, less what was spent
    after, api, _ = make(tmp_path, draft_cap=cap)
    assert after.write(ask(style="friendly")).state == "limit"
    assert api.sent == []


async def test_only_two_are_written_at_once(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good, good)
    assert writer.write(ask(league_id="1")).state == "writing"
    assert writer.write(ask(league_id="1")).state == "writing"  # the same: not twice
    assert writer.write(ask(league_id="2", who="account:2")).state == "writing"
    assert writer.write(ask(league_id="3", who="account:3")).state == "limit"
    await writer.close()


async def test_one_account_has_one_writing_at_a_time(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good, good, good)
    assert writer.write(ask(league_id="1")).state == "writing"
    assert writer.write(ask(league_id="2")).state == "limit"
    assert writer.write(ask(league_id="2", who="account:2")).state == "writing"
    await asyncio.gather(*writer._tasks)
    assert writer.write(ask(league_id="3")).state == "writing"  # the first is done
    await writer.close()


FREE = [
    failure(429, "rate_limit_error"),
    failure(400, "invalid_request_error"),
    failure(401, "authentication_error"),
]


@pytest.mark.parametrize("at_count", [True, False])
@pytest.mark.parametrize("refusal", FREE, ids=["busy", "limit", "key"])
async def test_a_free_refusal_is_not_kept_and_stops_all_writing_for_a_while(
    tmp_path: Path, refusal: httpx2.Response, at_count: bool
) -> None:
    clock = Clock()
    api = FakeApi(refusal, good, counted=refusal if at_count else 5000)
    if at_count:
        api.answers.pop(0)
    budget = LiveBudget(LiveSettings(model=MODEL), spend_file=tmp_path / "spend.json")
    writer = StoryWriter(api.sdk(), budget, LIST_PRICES, tmp_path, model=MODEL, clock=clock)
    assert (await written(writer, ask())).state == "none"
    assert budget.spent_today == 0
    assert list(tmp_path.glob("sleeper-*")) == []
    asked = len(api.counts)
    assert writer.write(ask()).state == "limit"
    assert writer.write(ask(league_id="9", who="account:2")).state == "limit"
    assert len(api.counts) == asked
    clock.now += PAUSE
    api.counted = 5000
    assert (await written(writer, ask())).state == "ready"


async def test_a_refused_rewrite_keeps_what_was_paid_for(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, one_bad_game, failure(429, "rate_limit_error"))
    found = await written(writer, ask())
    assert [i for i, _h, _t in found.games] == [0, 2, 3]
    assert writer.write(ask(league_id="9")).state == "limit"  # the pause holds


async def test_records_that_come_later_keep_the_text(tmp_path: Path) -> None:
    writer, api, _ = make(tmp_path, good)
    week = facts()
    await written(writer, ask(facts=week))
    past = [
        Game(week.season, week.week, g.first.team, g.second.team, g.first.points, g.second.points)
        for g in week.games
    ]
    told = with_history(week, past)
    assert told != week
    assert writer.write(ask(facts=told)).state == "ready"
    assert len(api.sent) == 1


async def test_a_part_about_records_no_longer_there_is_left_out(tmp_path: Path) -> None:
    def tells_the_run(body: dict[str, Any]) -> dict[str, Any]:
        said = json.loads(reply(body))
        said["games"][0]["text"] = "That is 87 in a row now."
        return message(json.dumps(said), used=(5000, 1000, 0))

    week = facts()
    first = week.games[0]
    run = Series(first_wins=87, second_wins=0, ties=0, run_before=86, run_after=87, ended_run=0)
    told = replace(week, games=(replace(first, series=run), *week.games[1:]))
    writer, _api, _ = make(tmp_path, tells_the_run)
    assert [i for i, _h, _t in (await written(writer, ask(facts=told))).games] == [0, 1, 2, 3]
    found = writer.read(ask(facts=week))
    assert (found.state, [i for i, _h, _t in found.games]) == ("ready", [1, 2, 3])


async def test_a_renamed_team_keeps_the_text_under_its_new_name(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good)
    week = facts()
    await written(writer, ask(facts=week))
    table = tuple(
        replace(line, name="Brand New") if line.name == "Gridiron Goats" else line
        for line in week.table
    )
    found = writer.write(ask(facts=replace(week, table=table)))
    assert found.state == "ready"
    assert "Brand New" in json.dumps(found.games)
    assert "Gridiron Goats" not in json.dumps(found.games)


async def test_nothing_is_paid_for_an_account_whose_texts_are_not_kept(tmp_path: Path) -> None:
    writer, api, _ = make(tmp_path, good)
    writer.forget("account:1")
    assert writer.write(ask(platform="espn")).state == "limit"
    assert api.counts == []


async def test_a_changed_week_shows_the_built_in_text(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good)
    await written(writer, ask())
    assert writer.read(ask(facts=facts(seed=4))).state == "failed"


async def test_an_espn_text_is_one_accounts_and_is_deleted_with_it(tmp_path: Path) -> None:
    writer, _api, _ = make(tmp_path, good, good)
    mine = ask(platform="espn")
    assert (await written(writer, mine)).state == "ready"
    assert writer.kept_for("account:1") == 1
    assert writer.kept_for("account:2") == 0
    assert writer.read(ask(who="account:2", platform="espn")).state == "none"
    assert writer.write(ask(league_id="9", platform="espn")).state == "writing"
    assert writer.forget("account:1") == 2
    await asyncio.gather(*writer._tasks)  # what was under way leaves nothing behind
    assert list(tmp_path.glob("espn-*")) == []


async def test_old_texts_are_removed_at_start(tmp_path: Path) -> None:
    writer, _api, budget = make(tmp_path, good)
    await written(writer, ask())
    later = datetime.now(UTC) + timedelta(days=201)
    StoryWriter(None, budget, LIST_PRICES, tmp_path, model=MODEL, clock=lambda: later)
    assert list(tmp_path.glob("sleeper-*")) == []


def test_it_is_off_unless_the_switch_the_folder_and_a_key_are_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = LIST_PRICES.as_of
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert writer_from_settings(Settings(environment="test"), today) is None
    assert writer_from_settings(Settings(environment="test", story_ai=True), today) is None

    def built(day: date = today, **changes: Any) -> bool:
        settings = Settings(environment="test", story_dir=tmp_path, **changes)
        writer = writer_from_settings(settings, day)
        assert writer is not None
        return writer.on

    assert not built(story_ai=True)  # no key
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-that-is-not-real")
    assert not built()  # the switch is off
    assert built(story_ai=True)
    assert not built(today + timedelta(days=46), story_ai=True)  # old prices
    assert writer_from_settings(
        Settings(environment="test", story_dir=tmp_path, story_ai=True, story_model="none"), today
    ) is None  # fmt: skip


async def test_a_rewrite_that_fails_keeps_what_passed(tmp_path: Path) -> None:
    writer, _api, budget = make(tmp_path, one_bad_game, failure(500))
    found = await written(writer, ask())
    assert [i for i, _h, _t in found.games] == [0, 2, 3]
    assert budget.spent_today == Decimal("0.001") + CEILING
