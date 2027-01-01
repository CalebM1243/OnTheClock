"""The news layer's events: what an agent may say about a player or team.

Agents read the evidence log (:mod:`ontheclock.news.evidence`) and say *what happened*,
never how much it matters: a closed list of event classes, each with a closed list of
details, a confidence, and at least one piece of evidence that points into the log (the
log line's number, its URL and a quote, and for a line of the news feed the number of the
article quoted). What an event is worth is decided elsewhere
(:mod:`ontheclock.news.effects`), from history, and with a bound.

Everything here is strict, because agent output is untrusted: an unknown class, detail,
key, team or player id, an over-long string, a number where a word belongs or a missing
quote rejects the event (and the rejection is kept, not dropped silently). An event is
usable at a cutoff only if every line of evidence it cites was fetched by then, which is
read from the log, not from anything the agent says.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from ontheclock.domain.nfl import NFL_TEAMS
from ontheclock.news.evidence import EvidenceError, EvidenceStore, Record
from ontheclock.news.gdelt import GdeltError, Item, names_player, parse_day
from ontheclock.news.sources import GDELT

MAX_EVENTS = 20_000
MAX_EVIDENCE = 5
MIN_QUOTE = 8
MAX_QUOTE = 400
MAX_URL = 500
MAX_NAME = 80
SEASON_GAMES = 17
LENGTH_UNKNOWN = "length_unknown"
_PLAYER_ID = re.compile(r"[0-9]{1,12}")
_SPACE = re.compile(r"\s+")


class EventClass(StrEnum):
    INJURY = "injury"
    SUSPENSION = "suspension"
    RETIREMENT = "retirement"
    DEPARTURE = "departure"
    ARRIVAL = "arrival"
    ROLE_CHANGE = "role_change"
    ROOKIE_ROLE = "rookie_role"
    QB_CHANGE = "qb_change"
    COACHING_CHANGE = "coaching_change"
    CAMP_REPORT = "camp_report"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def rank(self) -> int:
        return ("low", "medium", "high").index(self.value)


class Scope(StrEnum):
    PLAYER = "player"
    TEAM = "team"


# class -> (scope, the details an agent may choose from). ``None`` details: the class has
# no detail to choose.
CLASSES: dict[EventClass, tuple[Scope, tuple[str, ...] | None]] = {
    # how long he is out, as reported: the season; a long stretch (8+ games); a short one
    # (1-7 games); a problem expected to be over by week 1; or the text does not say
    EventClass.INJURY: (
        Scope.PLAYER,
        ("out_for_season", "out_long", "out_short", "back_by_week_1", LENGTH_UNKNOWN),
    ),
    EventClass.SUSPENSION: (Scope.PLAYER, None),  # with ``games``
    EventClass.RETIREMENT: (Scope.PLAYER, None),
    # leaves his team: traded, released, or leaves as a free agent; ``team`` is the old team
    EventClass.DEPARTURE: (Scope.PLAYER, ("traded", "released", "free_agent")),
    # joins a team: ``team`` is the new team
    EventClass.ARRIVAL: (Scope.PLAYER, ("traded", "signed", "drafted")),
    # the depth chart or coaches say his role grew or shrank
    EventClass.ROLE_CHANGE: (Scope.PLAYER, ("up", "down")),
    EventClass.ROOKIE_ROLE: (Scope.PLAYER, ("expected_starter", "rotation", "depth")),
    EventClass.QB_CHANGE: (Scope.TEAM, ("new_starter", "starter_hurt", "competition")),
    EventClass.COACHING_CHANGE: (Scope.TEAM, ("head_coach", "play_caller", "coordinator")),
    EventClass.CAMP_REPORT: (Scope.PLAYER, ("positive", "negative")),
}
_FIELDS = {"class", "player_id", "player_name", "team", "detail", "games", "confidence", "evidence"}
_EVIDENCE_FIELDS = {"seq", "url", "quote"}
_ITEM = "item"  # which article of a news feed line; such lines need it, others refuse it


class EventError(ValueError):
    """An event the schema refuses (the text says why)."""


@dataclass(frozen=True)
class Evidence:
    seq: int
    url: str
    quote: str
    item: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out = {"seq": self.seq, "url": self.url, "quote": self.quote}
        return out if self.item is None else out | {_ITEM: self.item}


@dataclass(frozen=True)
class Event:
    event_class: EventClass
    player_id: str | None
    player_name: str | None
    team: str | None
    detail: str | None
    games: int | None
    confidence: Confidence
    evidence: tuple[Evidence, ...]

    @property
    def scope(self) -> Scope:
        return CLASSES[self.event_class][0]

    @property
    def key(self) -> str:
        """What the event is about: the player id or the team."""
        return (self.player_id if self.scope is Scope.PLAYER else self.team) or ""

    @property
    def id(self) -> str:
        """A fingerprint of what was said and what it rests on (not of its wording of the
        player's name, which is only for people to read)."""
        fields = {
            "class": self.event_class.value,
            "key": self.key,
            "team": self.team,
            "detail": self.detail,
            "games": self.games,
            "evidence": [
                [e.seq, e.quote] if e.item is None else [e.seq, e.quote, e.item]
                for e in self.evidence
            ],
        }
        text = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "class": self.event_class.value,
            "confidence": self.confidence.value,
            "evidence": [e.to_dict() for e in self.evidence],
        }
        for name, value in (
            ("player_id", self.player_id),
            ("player_name", self.player_name),
            ("team", self.team),
            ("detail", self.detail),
            ("games", self.games),
        ):
            if value is not None:
                out[name] = value
        return out


# ---------------------------------------------------------------- reading agent output


def _text(raw: Mapping[str, Any], name: str, limit: int, *, required: bool = False) -> str | None:
    value = raw.get(name)
    if value is None:
        if required:
            raise EventError(f"{name} is required")
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise EventError(f"{name} must be text of 1 to {limit} characters")
    return value.strip()


def _evidence(raw: object) -> Evidence:
    if not isinstance(raw, dict) or set(raw) - {_ITEM} != _EVIDENCE_FIELDS:
        raise EventError("evidence must have exactly seq, url and quote (and item)")
    item = raw.get(_ITEM)
    if _ITEM in raw and (type(item) is not int or item < 1):
        raise EventError("evidence item must be a whole number from 1")
    seq = raw["seq"]
    if type(seq) is not int or seq < 1:
        raise EventError("evidence seq must be a whole number from 1")
    url = _text(raw, "url", MAX_URL, required=True) or ""
    if not url.startswith("https://"):
        raise EventError("evidence url must be https")
    quote = _text(raw, "quote", MAX_QUOTE, required=True) or ""
    if len(quote) < MIN_QUOTE:
        raise EventError(f"the quote must be at least {MIN_QUOTE} characters")
    return Evidence(seq, url, quote, item)


def _detail(event_class: EventClass, raw: Mapping[str, Any]) -> str | None:
    choices = CLASSES[event_class][1]
    detail = _text(raw, "detail", 40)
    if choices is None:
        if detail is not None:
            raise EventError(f"{event_class.value} takes no detail")
        return None
    if detail not in choices:
        raise EventError(f"detail must be one of {', '.join(choices)}")
    return detail


def _subject(event_class: EventClass, raw: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """(player id, team) after the rules of the class's scope."""
    player = _text(raw, "player_id", 12)
    team = _text(raw, "team", 3)
    if team is not None and team not in NFL_TEAMS:
        raise EventError("team must be an NFL team abbreviation")
    if CLASSES[event_class][0] is Scope.TEAM:
        if team is None or player is not None:
            raise EventError(f"{event_class.value} is about a team: give team, not player_id")
        return None, team
    if player is None or not _PLAYER_ID.fullmatch(player):
        raise EventError(f"{event_class.value} needs a player_id of digits")
    if event_class in (EventClass.DEPARTURE, EventClass.ARRIVAL) and team is None:
        raise EventError(f"{event_class.value} needs the team")
    return player, team


def _games(event_class: EventClass, raw: Mapping[str, Any]) -> int | None:
    games = raw.get("games")
    if event_class is not EventClass.SUSPENSION:
        if games is not None:
            raise EventError("only a suspension has games")
        return None
    if type(games) is not int or not 1 <= games <= SEASON_GAMES:
        raise EventError(f"suspension games must be a whole number from 1 to {SEASON_GAMES}")
    return games


def parse_event(raw: object) -> Event:
    """One event from a decoded JSON object; :class:`EventError` says what is wrong."""
    if not isinstance(raw, dict):
        raise EventError("an event is an object")
    unknown = set(raw) - _FIELDS
    if unknown:
        raise EventError(f"unknown field {sorted(unknown)[0]!r}")
    class_name, confidence_name = raw.get("class"), raw.get("confidence")
    try:
        if not isinstance(class_name, str) or not isinstance(confidence_name, str):
            raise ValueError
        event_class, confidence = EventClass(class_name), Confidence(confidence_name)
    except ValueError:
        raise EventError("class or confidence is not one of the closed lists") from None
    items = raw.get("evidence")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_EVIDENCE:
        raise EventError(f"give 1 to {MAX_EVIDENCE} pieces of evidence")
    player, team = _subject(event_class, raw)
    name = _text(raw, "player_name", MAX_NAME)
    if player is not None and not _surname(name):
        raise EventError("a player event needs player_name, so the quote can be checked for it")
    return Event(
        event_class,
        player,
        name,
        team,
        _detail(event_class, raw),
        _games(event_class, raw),
        confidence,
        tuple(_evidence(item) for item in items),
    )


@dataclass(frozen=True)
class Rejected:
    index: int
    reason: str


def parse_events(text: str) -> tuple[list[Event], list[Rejected]]:
    """Events from an agent's JSON (a list of objects). Bad ones are returned as
    :class:`Rejected`, never raised and never dropped without a trace; a duplicate event
    (same id) is kept once. Text that is not a list is :class:`EventError`."""
    try:
        raw = json.loads(text)
    except ValueError:
        raise EventError("the output is not JSON") from None
    if not isinstance(raw, list) or len(raw) > MAX_EVENTS:
        raise EventError(f"the output must be a list of at most {MAX_EVENTS} events")
    events: dict[str, Event] = {}
    rejected: list[Rejected] = []
    for index, item in enumerate(raw):
        try:
            event = parse_event(item)
        except EventError as exc:
            rejected.append(Rejected(index, str(exc)))
            continue
        events.setdefault(event.id, event)
    return list(events.values()), rejected


# ------------------------------------------------------- checking against the evidence log

_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def _flat(text: str) -> str:
    """Case, spacing and the shape of an apostrophe are not what a quote is about."""
    return _SPACE.sub(" ", text.replace("\u2019", "'")).strip().casefold()


class EvidenceIndex:
    """The log read once: its lines by number, and each body (flattened) the first time
    it is asked for. Build one for a whole list of events, not one per event."""

    def __init__(self, store: EvidenceStore) -> None:
        self._store = store
        self.records: dict[int, Record] = {r.seq: r for r in store.records()}
        self._bodies: dict[int, str] = {}
        self._items: dict[int, dict[int, Item]] = {}

    def items(self, seq: int) -> dict[int, Item]:
        """The articles of a news feed line, by number (none if the body cannot be read)."""
        if seq not in self._items:
            try:
                found = parse_day(self._store.load(self.records[seq]))
            except (EvidenceError, GdeltError):
                found = []
            self._items[seq] = {i.item: i for i in found}
        return self._items[seq]

    def body(self, seq: int) -> str:
        if seq not in self._bodies:
            try:
                raw = self._store.load(self.records[seq]).decode("utf-8", errors="replace")
            except EvidenceError:
                raw = ""
            self._bodies[seq] = _flat(raw)
        return self._bodies[seq]


def _about(event: Event) -> str | None:
    """The word a body must contain for a quote to be about this event: the player's
    surname when his name is given, the team code for a team event."""
    if event.scope is Scope.TEAM:
        return (event.team or "").casefold() or None
    return _surname(event.player_name)


# What headlines call a team. They almost never use its code, and as words some codes
# (NO, WAS) would match any text, so news feed text is matched on the nickname.
NICKNAMES = {
    "ARI": "cardinals",
    "ATL": "falcons",
    "BAL": "ravens",
    "BUF": "bills",
    "CAR": "panthers",
    "CHI": "bears",
    "CIN": "bengals",
    "CLE": "browns",
    "DAL": "cowboys",
    "DEN": "broncos",
    "DET": "lions",
    "GB": "packers",
    "HOU": "texans",
    "IND": "colts",
    "JAX": "jaguars",
    "KC": "chiefs",
    "LAC": "chargers",
    "LAR": "rams",
    "LV": "raiders",
    "MIA": "dolphins",
    "MIN": "vikings",
    "NE": "patriots",
    "NO": "saints",
    "NYG": "giants",
    "NYJ": "jets",
    "PHI": "eagles",
    "PIT": "steelers",
    "SEA": "seahawks",
    "SF": "49ers",
    "TB": "buccaneers",
    "TEN": "titans",
    "WAS": "commanders",
}


def _surname(name: str | None) -> str | None:
    parts = [p.strip(".,") for p in (name or "").casefold().split()]
    names = [p for p in parts if p and p not in _SUFFIXES]
    return names[-1] if names and len(names[-1]) >= 2 else None


def check_evidence(event: Event, index: EvidenceIndex) -> list[str]:
    """What is wrong with the evidence an event cites: a line that is not in the log, a
    URL that is not the line's, a quote that the stored text does not contain, or text
    that never mentions the player (surname) or team the event is about. The text is the
    stored body, except on a news feed line, where a day's body names hundreds of players:
    there it is the title or summary of the article ``item`` alone, which must hold the player's
    full name. This proves the text
    exists and is about the right name; it does not prove the text says what the event
    claims (that is the audit, #425)."""
    problems: list[str] = []
    for cited in event.evidence:
        problem = _check_cited(event, cited, index)
        if problem:
            problems.append(f"seq {cited.seq}: {problem}")
    return problems


def _check_cited(event: Event, cited: Evidence, index: EvidenceIndex) -> str | None:
    record = index.records.get(cited.seq)
    if record is None:
        return "no such line in the log"
    if record.url != cited.url:
        return f"the url is not the line's ({record.url})"
    word = _about(event)
    words = [word] if word else []
    full_name = None
    if record.source == GDELT.id:
        if cited.item is None:
            return "evidence on a news feed line needs the item it quotes"
        article = index.items(cited.seq).get(cited.item)
        if article is None:
            return f"the line has no item {cited.item}"
        texts = [_flat(article.title), _flat(article.desc)]
        where = f"item {cited.item}"
        if event.scope is Scope.TEAM:
            words = [NICKNAMES[event.team or ""]]
        else:  # a surname is shared by many: every item was kept for a full name
            words, full_name = [], event.player_name
    elif cited.item is not None:
        return "only evidence on a news feed line has an item"
    else:
        texts = [index.body(cited.seq)]
        where = "the stored body"
    if not any(_flat(cited.quote) in text for text in texts):
        return f"the quote is not in {where}"
    if full_name is not None and not names_player(full_name, *texts):
        return f"{where} never names {full_name!r}"
    if words and not any(re.search(rf"\b{re.escape(w)}\b", t) for w in words for t in texts):
        return f"{where} never mentions {words[0]!r}"
    return None


def known_by(event: Event, index: EvidenceIndex) -> datetime | None:
    """When the event could first have been known: the latest fetch time among its
    evidence (None when a cited line is not in the log). Read from the log, never from
    the agent."""
    times = [index.records[e.seq].fetched_at for e in event.evidence if e.seq in index.records]
    if len(times) != len(event.evidence):
        return None
    return max(times)


def usable(events: Iterable[Event], store: EvidenceStore, cutoff: datetime) -> list[Event]:
    """The events to trust at ``cutoff`` (a time with a zone): every cited line is in the
    log, the quotes are in the stored bodies and about the right name, and the evidence
    was all fetched by the cutoff. The log is read once."""
    if cutoff.tzinfo is None:
        raise ValueError("the cutoff must carry a time zone")
    index = EvidenceIndex(store)
    out = []
    for event in events:
        when = known_by(event, index)
        if when is not None and when <= cutoff and not check_evidence(event, index):
            out.append(event)
    return out
