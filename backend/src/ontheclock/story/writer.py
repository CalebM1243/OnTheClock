"""Claude's version of a week's recap, in two styles (docs/STORY.md, "Written by Claude").

**When on, this costs money**, so it is off unless the owner turns it on. One writing per
league, week and style, started by the first person who asks, in the background; the page
shows the built-in sentences until it is ready, and keeps them for any part that did not
pass :mod:`ontheclock.story.check`.

The bargain with the money is the one of the live news checks
(:class:`~ontheclock.research.live.LiveBudget`): a request's ceiling is reserved before it
is sent, under the league week's, the account's day, the server's day and the month's
cap; a reply that does not say what it cost, a timeout or a shutdown is charged in full;
the SDK never retries on its own.

A kept text holds tokens, never a name. It is filled in when it is read, and only while the
week's facts are still the ones it was written from.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from ontheclock.config import Settings
from ontheclock.research.anthropic_client import provider_words, usage_of
from ontheclock.research.costs import (
    LIST_PRICES,
    BudgetExceededError,
    PriceList,
    UnknownModelError,
    Usage,
    dollars,
)
from ontheclock.research.live import Hold, LiveBudget, LiveSettings, SpendFileError
from ontheclock.sessions.news import KEY_VARIABLE, MAX_PRICE_AGE_DAYS, SPEND_FILE
from ontheclock.sessions.tasks import stop_tasks
from ontheclock.story.check import faults
from ontheclock.story.facts import WeekFacts
from ontheclock.story.sheet import MEETINGS, Allowed, Sheet, fact_sheet, fill

# The SDK is some 50 MB of memory: it is imported only by the code that calls it.
if TYPE_CHECKING:
    import anthropic
    from anthropic.types import Message, MessageParam, OutputConfigParam

log = logging.getLogger(__name__)

Style = Literal["roast", "friendly"]
State = Literal["none", "writing", "ready", "failed", "limit"]
STYLES: tuple[Style, ...] = ("roast", "friendly")

LIMITS = Usage(input_tokens=12_000, output_tokens=8_000)
"""One request's limits: a ten-team week is about 5,000 tokens in and, with thinking, 4,000
out. The output limit is also ``max_tokens``."""
TIMEOUT_SECONDS = 180.0
AT_ONCE = 2
"""Writings under way on the whole server; one account has one at a time."""
PAUSE = timedelta(minutes=10)
"""How long nothing new is written after a request was turned away for nothing (the key's
own limit, a wrong key, a busy provider): the next would be too."""
KEEP_DAYS = 200
"""Kept texts older than this are removed when the server starts: past a season's end."""
HEADLINE_CHARS = 90
TEXT_CHARS = 600
CHAT_CHARS = 620
"""The group chat copy, before names are filled in (the page's limit is 700)."""

_PARTS = {"headline": HEADLINE_CHARS, "watch": TEXT_CHARS, "chat": CHAT_CHARS}

SYSTEM = """You write the weekly recap of a fantasy football league from a fact sheet.

Teams and players appear only as tokens such as [T4] and [P12]. Write the tokens exactly as
given wherever you mean that team or player; the names are filled in later. Never write a
name of your own.

Use only the facts on the sheet. Every number you write, in digits or words, must be one of
that game's numbers. Say nothing about days, times, weather, injuries, plays, touchdowns,
yards or anything anyone said, and quote nobody.

Jokes are about lineups, scores and luck, never about a person: nothing about looks, wits,
family, money, health or any group of people, and no profanity.

Write plain sentence case, one decimal for points, and no exclamation marks. "games" has one
entry for every game on the sheet, by its "game" number. "watch" is one sentence about one of
next week's games, or "" when there are none. "chat" is the whole week for a group chat,
under 600 characters, plain lines."""

TONES: Mapping[Style, str] = {
    "roast": "Style: a roast. Tease the lineups and the luck, sharply but kindly.",
    "friendly": "Style: friendly and upbeat. Credit the winners and be gentle with the losers.",
}


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_TEXT = {"type": "string"}
SCHEMA = _object(
    {
        "headline": _TEXT,
        "games": {
            "type": "array",
            "items": _object({"game": {"type": "integer"}, "headline": _TEXT, "text": _TEXT}),
        },
        "watch": _TEXT,
        "chat": _TEXT,
    }
)


@dataclass(frozen=True)
class Written:
    """What a reader gets. A part that is ``None`` (or a game not listed) is shown with the
    built-in sentences."""

    state: State
    headline: str | None = None
    games: tuple[tuple[int, str, str], ...] = ()
    """(index into the week's games, headline, text)."""
    watch: str | None = None
    chat: str | None = None


@dataclass(frozen=True)
class Trial:
    """One request as the try-out command keeps it: every part, passed or not."""

    reply: str
    """What came back, names filled in ("" when nothing usable did)."""
    parts: int
    failed: int
    wrong: tuple[str, ...]
    cost: Decimal
    error: str = ""


@dataclass(frozen=True)
class Ask:
    """One league's finished week, and who is asking."""

    platform: Literal["sleeper", "espn"]
    league_id: str
    facts: WeekFacts
    style: Style
    who: str
    """The caller's key: their day cap, and, for ESPN, whose text it is."""


class WriteFailedError(Exception):
    """No usable reply. ``usage`` is what was billed, or ``None`` when that is not known.
    ``refused``: turned away before any work, for a reason that is not this week's."""

    def __init__(self, why: str, usage: Usage | None = None, *, refused: bool = False) -> None:
        super().__init__(why)
        self.usage = usage
        self.refused = refused


class StoryWriter:
    """One server's kept texts, and the writing of new ones. ``client=None`` or
    ``budget=None``: nothing new is written (kept texts are still not shown: off is off)."""

    def __init__(
        self,
        client: anthropic.AsyncAnthropic | None,
        budget: LiveBudget | None,
        prices: PriceList,
        folder: Path,
        *,
        model: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.model = model
        self.prices = prices
        self._client = (
            None if client is None else client.with_options(max_retries=0, timeout=TIMEOUT_SECONDS)
        )
        self._budget = budget
        self._folder = folder
        self._clock = clock
        self._tasks: set[asyncio.Task[None]] = set()
        self._writing: set[str] = set()
        self._busy: set[str] = set()
        """The accounts with a writing under way."""
        self._forgotten: set[str] = set()
        self._paused_until: datetime | None = None
        prices.ceiling(model, LIMITS)  # a model without a price: refuse now
        self._prune()

    @property
    def on(self) -> bool:
        return self._client is not None and self._budget is not None

    def read(self, ask: Ask) -> Written:
        """What is there now; starts nothing."""
        path = self._path(ask)
        if path.name in self._writing:
            return Written("writing")
        kept = _load(path)
        if kept is None:
            return Written("none")
        sheet = fact_sheet(ask.facts)
        if kept.get("facts") != _digest(sheet):
            return Written("failed")  # the week's figures changed since it was written
        return _shown(kept, sheet)

    def write(self, ask: Ask) -> Written:
        """What is there, after starting the writing if nobody has. Never waits for the
        model and never raises."""
        found = self.read(ask)
        if found.state != "none" or not self.on:
            return found
        if not self._free_for(ask):
            return Written("limit")
        sheet = fact_sheet(ask.facts)
        path = self._path(ask)
        hold = self._reserve(ask, path)
        if hold is None:
            return Written("limit")
        try:
            # Written before the request: a restart in the middle never writes twice.
            self._keep(path, ask, {"facts": _digest(sheet), "state": "failed"})
        except OSError:
            log.exception("week recap: the text folder can't be written")
            self._settle(hold, Decimal(0))
            return Written("failed")
        self._writing.add(path.name)
        self._busy.add(ask.who)
        task = asyncio.create_task(self._write(ask, sheet, path, hold), name="week-recap")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return Written("writing")

    async def try_once(self, facts: WeekFacts, style: Style) -> Trial:
        """One request and no rewrite, for ``ontheclock story try``. No caps and nothing
        kept here: the caller counts the money."""
        sheet = fact_sheet(facts)
        try:
            message, usage = await self._ask([{"role": "user", "content": _prompt(sheet, style)}])
            data = _parsed(message)
        except WriteFailedError as exc:
            cost = (
                self.prices.ceiling(self.model, LIMITS)
                if exc.usage is None
                else self.prices.cost(self.model, exc.usage)
            )
            return Trial("", 0, 0, (), cost, str(exc))
        good, wrong = _sort(data, sheet)
        failed = len({line.partition(":")[0] for line in wrong})
        reply = fill(json.dumps(data, indent=2), sheet.names)
        cost = self.prices.cost(self.model, usage)
        return Trial(reply, len(good) + failed, failed, tuple(wrong), cost)

    async def close(self) -> None:
        """Stop what is under way (charged in full)."""
        await asyncio.sleep(0)  # a task cancelled before it starts would settle nothing
        tasks, self._tasks = set(self._tasks), set()
        await stop_tasks(*tasks)

    def kept_for(self, who: str) -> int:
        """Texts kept for this account alone (its ESPN leagues)."""
        return len(self._files_of(who))

    def forget(self, who: str) -> int:
        """Remove them, and keep nothing a writing under way brings back."""
        self._forgotten.add(self._scope("espn", who))
        files = self._files_of(who)
        for path in files:
            path.unlink(missing_ok=True)
        return len(files)

    # ------------------------------------------------------------------ pieces

    def _free_for(self, ask: Ask) -> bool:
        """Whether a writing may start for this person now, money aside."""
        if self._paused_until is not None and self._clock() < self._paused_until:
            return False
        if len(self._tasks) >= AT_ONCE or ask.who in self._busy:
            return False
        # Nothing would be kept for a forgotten account: each visit would pay again.
        return self._scope("espn", ask.who) not in self._forgotten

    def _scope(self, platform: str, who: str) -> str:
        """The start of a file's name: Sleeper leagues are public and share their texts;
        an ESPN read belongs to the account that sent it."""
        if platform == "sleeper":
            return "sleeper"
        return "espn-" + hashlib.sha256(who.encode()).hexdigest()[:16]

    def _week(self, ask: Ask) -> str:
        key = f"{ask.platform}:{ask.league_id}:{ask.facts.season}:{ask.facts.week}"
        return hashlib.sha256(key.encode()).hexdigest()[:24]

    def _path(self, ask: Ask) -> Path:
        scope = self._scope(ask.platform, ask.who)
        return self._folder / f"{scope}-{self._week(ask)}-{ask.style}.json"

    def _files_of(self, who: str) -> list[Path]:
        return sorted(self._folder.glob(self._scope("espn", who) + "-*.json"))

    def _keep(self, path: Path, ask: Ask, data: Mapping[str, Any]) -> None:
        if self._scope(ask.platform, ask.who) in self._forgotten:
            return
        part = path.with_suffix(".part")
        part.write_text(json.dumps(data), encoding="utf-8")
        os.replace(part, path)

    def _prune(self) -> None:
        oldest = (self._clock() - timedelta(days=KEEP_DAYS)).timestamp()
        for path in [*self._folder.glob("*-*.json"), *self._folder.glob("*.part")]:
            with contextlib.suppress(OSError):
                if path.stat().st_mtime < oldest:
                    path.unlink()

    def _week_spent(self, ask: Ask, path: Path) -> Decimal:
        """What both styles of this league week have cost, from the kept files."""
        total = Decimal(0)
        for style in STYLES:
            kept = _load(path.with_name(path.name.replace(f"-{ask.style}.", f"-{style}.")))
            if kept is not None:
                with contextlib.suppress(InvalidOperation):
                    total += Decimal(str(kept.get("spent", "0")))
        return total

    def _reserve(self, ask: Ask, path: Path) -> Hold | None:
        assert self._budget is not None  # noqa: S101 - write() checked `on`
        most = self.prices.ceiling(self.model, LIMITS)
        if self._week_spent(ask, path) + most > self._budget.settings.draft_cap:
            log.info("week recap: not written (this league week has had its share)")
            return None
        try:
            return self._budget.reserve(f"story:{self._week(ask)}", most, "week recap", who=ask.who)
        except BudgetExceededError as exc:
            log.info("week recap: not written (%s)", exc)
        except SpendFileError as exc:
            log.warning("week recap: not written (%s)", exc)
        return None

    def _settle(self, hold: Hold, cost: Decimal | None) -> Decimal:
        assert self._budget is not None  # noqa: S101
        self._budget.settle(hold, cost)
        return hold.draft.amount if cost is None else cost

    async def _write(self, ask: Ask, sheet: Sheet, path: Path, hold: Hold) -> None:
        kept: dict[str, Any] = {"facts": _digest(sheet), "state": "failed"}
        spent = Decimal(0)
        open_hold: Hold | None = hold
        refused = False
        try:
            messages: list[MessageParam] = [{"role": "user", "content": _prompt(sheet, ask.style)}]
            message, usage = await self._ask(messages)
            spent += self._settle(hold, self.prices.cost(self.model, usage))
            open_hold = None
            parts, wrong = _sort(_parsed(message), sheet)
            if parts:  # kept now: a rewrite that fails must not lose what passed
                kept.update(state="ready", parts=parts, model=self.model)
            if wrong:
                open_hold = self._reserve(ask, path)
                if open_hold is not None:
                    messages += [
                        {"role": "assistant", "content": message.content},
                        {"role": "user", "content": _again(wrong)},
                    ]
                    message, usage = await self._ask(messages)
                    spent += self._settle(open_hold, self.prices.cost(self.model, usage))
                    open_hold = None
                    better, _still = _sort(_parsed(message), sheet)
                    parts = {**better, **parts}
                    if parts:
                        kept.update(state="ready", parts=parts, model=self.model)
        except WriteFailedError as exc:
            log.warning("week recap: %s", exc)
            refused = exc.refused
            if open_hold is not None:
                cost = None if exc.usage is None else self.prices.cost(self.model, exc.usage)
                spent += self._settle(open_hold, cost)
                open_hold = None
        finally:
            if open_hold is not None:  # stopped or a fault: it may have been billed
                spent += self._settle(open_hold, None)
            kept["spent"] = str(spent)
            self._writing.discard(path.name)
            self._busy.discard(ask.who)
            if refused:
                self._paused_until = self._clock() + PAUSE
            try:
                if refused and not spent:  # free, and not this week's fault: ask again later
                    path.unlink(missing_ok=True)  # noqa: ASYNC240  (one small file)
                else:
                    self._keep(path, ask, kept)
            except OSError:
                log.exception("week recap: the text could not be kept")
            log.info("week recap: %s, %s", kept["state"], dollars(spent))

    async def _ask(self, messages: list[MessageParam]) -> tuple[Message, Usage]:
        import anthropic

        assert self._client is not None  # noqa: S101
        output: OutputConfigParam = {
            "effort": "low",
            "format": {"type": "json_schema", "schema": SCHEMA},
        }
        try:
            counted = await self._client.messages.count_tokens(
                model=self.model, system=SYSTEM, messages=messages, output_config=output
            )
        except anthropic.APIError as error:
            raise WriteFailedError(
                _why("the prompt could not be counted", error), NO_USE, refused=True
            ) from error
        tokens = getattr(counted, "input_tokens", None)
        if not isinstance(tokens, int) or tokens > LIMITS.input_tokens:
            raise WriteFailedError(f"the week is too long to send ({tokens} tokens)", NO_USE)
        try:
            message = await self._client.messages.create(
                model=self.model,
                max_tokens=LIMITS.output_tokens,
                system=SYSTEM,
                messages=messages,
                output_config=output,
            )
        except anthropic.APIStatusError as error:
            unsure = error.status_code >= 500 or error.status_code == 408
            raise WriteFailedError(
                _why("the request failed", error),
                None if unsure else NO_USE,
                refused=not unsure,
            ) from error
        except (anthropic.APIError, ValueError) as error:
            raise WriteFailedError(f"no usable reply ({type(error).__name__})") from error
        usage = usage_of(message)
        if usage is None or not isinstance(message.content, list):
            raise WriteFailedError("the reply does not say what it cost")
        if message.stop_reason != "end_turn":  # a refusal, cut off, or off the schema
            raise WriteFailedError(f"the reply stopped early ({message.stop_reason})", usage)
        return message, usage


NO_USE = Usage(0, 0, 0)


def _why(what: str, error: anthropic.APIError) -> str:
    return f"{what} ({type(error).__name__} {provider_words(error)})".strip()


def _prompt(sheet: Sheet, style: Style) -> str:
    return f"{TONES[style]}\n\nThe fact sheet:\n{json.dumps(sheet.facts)}"


def _again(wrong: list[str]) -> str:
    listed = "\n".join(f"- {line}" for line in wrong[:40])
    return (
        "Some of that can't be shown. Write the whole reply again, putting these right:\n" + listed
    )


def _parsed(message: Message) -> Mapping[str, Any]:
    text = "".join(b.text for b in message.content if b.type == "text")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise WriteFailedError("the reply is not the object asked for", usage_of(message))
    return data


def _sort(data: Mapping[str, Any], sheet: Sheet) -> tuple[dict[str, Any], list[str]]:
    """The parts that pass, and what is wrong with the rest."""
    good: dict[str, Any] = {}
    wrong: list[str] = []
    for part, limit in _PARTS.items():
        text = _clean(data.get(part))
        if part == "watch" and not text:
            continue
        found = _faults(text, sheet.week, limit)
        if found:
            wrong += [f"{part}: {f}" for f in found]
        else:
            good[part] = text
    listed = data.get("games")
    entries = {
        e["game"]: e
        for e in (listed if isinstance(listed, list) else [])
        if isinstance(e, dict) and isinstance(e.get("game"), int)
    }
    for i, allowed in enumerate(sheet.games):
        entry = entries.get(i, {})
        headline, text = _clean(entry.get("headline")), _clean(entry.get("text"))
        found = _faults(headline, allowed, HEADLINE_CHARS) + _faults(text, allowed, TEXT_CHARS)
        if found:
            wrong += [f"game {i}: {f}" for f in found]
        else:
            good[f"game {i}"] = [headline, text]
    return good, wrong


def _faults(text: str, allowed: Allowed, limit: int) -> list[str]:
    return faults(text, tokens=allowed.tokens, numbers=allowed.numbers, limit=limit)


def _clean(value: object) -> str:
    return value.replace("!", ".").strip() if isinstance(value, str) else ""


def _digest(sheet: Sheet) -> str:
    """Changes when a figure of the week, or the player a token stands for, changes. Not
    when a team is renamed (its token is its number) or the head-to-head records arrive
    later: a part that needs a number no longer there is turned down when it is read."""
    games = [{k: v for k, v in g.items() if k != MEETINGS} for g in sheet.facts["games"]]
    players = {token: name for token, name in sheet.names.items() if token.startswith("[P")}
    said = json.dumps([{**sheet.facts, "games": games}, players], sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return {}  # there, but not readable: count it as written
    return data if isinstance(data, dict) else {}


def _shown(kept: Mapping[str, Any], sheet: Sheet) -> Written:
    """A kept writing with its names in, each part checked once more."""
    parts = kept.get("parts")
    if kept.get("state") != "ready" or not isinstance(parts, dict):
        return Written("failed")
    stored = {
        "headline": parts.get("headline"),
        "watch": parts.get("watch"),
        "chat": parts.get("chat"),
        "games": [
            {"game": i, "headline": pair[0], "text": pair[1]}
            for i in range(len(sheet.games))
            if isinstance(pair := parts.get(f"game {i}"), list) and len(pair) == 2
        ],
    }
    good, _wrong = _sort(stored, sheet)
    games = tuple(
        (i, fill(good[key][0], sheet.names), fill(good[key][1], sheet.names))
        for i in range(len(sheet.games))
        if (key := f"game {i}") in good
    )
    whole = {part: fill(good[part], sheet.names) if part in good else None for part in _PARTS}
    return Written("ready", whole["headline"], games, whole["watch"], whole["chat"])


def writer_from_settings(settings: Settings, today: date | None = None) -> StoryWriter | None:
    """The server's writer, or ``None`` without ``story_dir``. It writes only when
    ``story_ai`` is on, the key variable is set and the price list is fresh enough; why
    not is logged. Without that it still counts and deletes what it kept before."""
    folder = settings.story_dir
    if folder is None:
        if settings.story_ai:
            log.warning("week recap writing is off: it needs ONTHECLOCK_STORY_DIR")
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        client, budget = _paid(settings, folder, today or datetime.now(UTC).date())
        return StoryWriter(client, budget, LIST_PRICES, folder, model=settings.story_model)
    except (ValueError, OSError, UnknownModelError, SpendFileError) as exc:
        log.warning("week recap writing is off: %s", exc)
        return None


def _paid(
    settings: Settings, folder: Path, today: date
) -> tuple[anthropic.AsyncAnthropic | None, LiveBudget | None]:
    """The client and the caps when writing is on, else neither."""
    if not settings.story_ai:
        return None, None
    if (today - LIST_PRICES.as_of).days > MAX_PRICE_AGE_DAYS:
        log.warning("week recap writing is off: read the prices again (research/costs.py)")
        return None, None
    if not os.environ.get(KEY_VARIABLE):
        log.warning("week recap writing is off: it needs %s", KEY_VARIABLE)
        return None, None
    caps = LiveSettings(
        model=settings.story_model,
        draft_cap=settings.story_week_cap,
        account_day_cap=settings.story_account_day_cap,
        day_cap=settings.story_day_cap,
        month_cap=settings.story_month_cap,
        max_drafts=2000,
    )
    budget = LiveBudget(caps, spend_file=folder / SPEND_FILE)
    log.warning("week recap writing is ON: it costs money (%s a month at most)",
                dollars(caps.month_cap))  # fmt: skip
    import anthropic  # only now that writing is on (tests/unit/test_start_memory.py)

    return anthropic.AsyncAnthropic(), budget


__all__ = [
    "LIMITS",
    "STYLES",
    "Ask",
    "State",
    "StoryWriter",
    "Style",
    "Trial",
    "Written",
    "writer_from_settings",
]
