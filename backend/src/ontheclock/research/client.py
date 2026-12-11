"""The seam between a research run and a model, and the checks on what comes back.

A run never talks to a provider itself. It hands a :class:`ModelRequest` to a
:class:`ModelClient` and gets a :class:`ModelReply` with the text and what the call
used. The prompts come from a :class:`PromptBook`. Neither has a real implementation
in this package: tests use scripted ones, and the client for a real model is a
separate piece.

**What a client must do** (the cost cap rests on it):

* Send no more than ``request.limits.input_tokens`` of input (count first, and raise
  :class:`ModelCallError` instead of sending more), ask for at most
  ``limits.output_tokens`` of output, and allow at most ``limits.searches`` searches.
* Report in ``ModelReply.usage`` everything the provider billed for the call,
  cache reads and writes included as input.
* Raise :class:`ModelCallError` for a call that failed, with the usage if the
  provider reported any. Without usage the run charges the call its whole
  reservation.

**What a judge's reply must be**: one JSON object with the effect fields of a
:class:`~ontheclock.valuation.findings.Finding`. The model does not get to say which
player or criterion it is about, or the date: those come from the step. Links it cites
must be among the source pack's own; others are removed. A finding that moves a
player's numbers with no link left to show for it is refused. The pack is text from
the open web, so it can contain instructions aimed at the judge; these checks, the
bounds on every field and the combiner's clip are what stand between such text and a
player's value.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

from pydantic import ValidationError

from ontheclock.research.costs import Usage
from ontheclock.research.plan import CriterionSpec, ResearchPlayer, StepKind
from ontheclock.research.store import MAX_OBJECTIONS, SourcePack, is_link
from ontheclock.valuation.findings import Finding

_FROM_THE_STEP = frozenset({"player_id", "criterion", "as_of"})
_FROM_THE_MODEL = frozenset(
    {
        "points_pct",
        "games_expected",
        "spread_pct",
        "upside_pct",
        "confidence",
        "summary",
        "evidence",
    }
)
MAX_REPLY_CHARS = 400_000
MAX_EVIDENCE = 20
MAX_SUMMARY_CHARS = 600
"""Both as :class:`~ontheclock.valuation.findings.Finding` allows. A longer summary is
cut, not refused: refusing it would pay for the call twice."""


_SENTENCE_END = re.compile(r"[.!?][\"')\]\u201d\u2019]*(?=\s)")
"""Where a sentence ends: its mark, any quote or bracket that closes with it, then
white space (a line break counts)."""


def shorten(text: str, limit: int = MAX_SUMMARY_CHARS) -> str:
    """``text`` in at most ``limit`` characters, ending where a sentence ends if one
    ends in the second half of what fits, else with "..." after a word (or, when the
    last word starts in the first half, after as much of it as fits: one very long
    word must not cost the rest). A summary cut in the middle of a word with nothing
    to show for it reads as a fault in the finding."""
    text = text.strip()
    if len(text) <= limit:
        return text
    if limit < 4:
        return text[: max(limit, 0)]  # no room for "..."
    fits = text[:limit]
    ends = [m.end() for m in _SENTENCE_END.finditer(text[: limit + 1]) if m.end() <= limit]
    if ends and ends[-1] > limit // 2:
        return fits[: ends[-1]]
    room = fits[: limit - 3]
    word = max(room.rfind(mark) for mark in (" ", "\n", "\t"))
    if word >= len(room) // 2:
        room = room[:word]
    return room.rstrip(" ,;:\n\t") + "..."


def printable(text: str) -> str:
    """``text`` with every character a terminal would act on made a space. Line
    breaks stay."""
    return "".join(ch if ch == "\n" or ch.isprintable() else " " for ch in text)


@dataclass(frozen=True)
class Prompt:
    system: str
    text: str
    reply_schema: Mapping[str, Any] | None = None
    """The JSON schema the reply must follow, for a client that can hold a model to
    one. The reply is checked either way (:func:`parse_finding`)."""


@dataclass(frozen=True)
class ModelRequest:
    kind: StepKind
    model: str
    prompt: Prompt
    limits: Usage
    """Input tokens it may send, output tokens it may get, searches it may make."""


@dataclass(frozen=True)
class ModelReply:
    text: str
    usage: Usage
    sources: tuple[str, ...] = ()
    """Pages a searching call read, as the provider reports them."""
    complete: bool = True
    """False when the reply was cut short (it ran into its output limit). A judge's
    cut-off reply is not used; a gatherer's notes are kept as far as they got."""


class ModelCallError(Exception):
    """A call failed. ``usage`` is what the provider billed for it, if known."""

    def __init__(self, message: str, *, usage: Usage | None = None, retry: bool = True) -> None:
        super().__init__(message)
        self.usage = usage
        self.retry = retry


class ModelClient(Protocol):
    async def complete(self, request: ModelRequest) -> ModelReply: ...


class PromptBook(Protocol):
    """Writes the prompts. Changing what one returns means changing the matching
    version in the settings, or cached work is taken for current."""

    def gather(self, player: ResearchPlayer, season: str, today: date) -> Prompt: ...

    def judge(
        self, spec: CriterionSpec, player: ResearchPlayer, pack: SourcePack, today: date
    ) -> Prompt: ...

    def team(
        self, spec: CriterionSpec, team: str, packs: Sequence[SourcePack], today: date
    ) -> Prompt: ...

    def escalate(
        self,
        spec: CriterionSpec,
        player: ResearchPlayer,
        pack: SourcePack,
        first: Finding,
        today: date,
    ) -> Prompt: ...

    def review(
        self, player: ResearchPlayer, pack: SourcePack, finding: Finding, today: date
    ) -> Prompt: ...

    def revise(
        self,
        spec: CriterionSpec,
        player: ResearchPlayer,
        pack: SourcePack,
        finding: Finding,
        objections: Sequence[str],
        today: date,
    ) -> Prompt: ...


class ReplyError(ValueError):
    """A reply that cannot be used."""


@dataclass(frozen=True)
class ParsedFinding:
    finding: Finding
    evidence_dropped: int
    effects_dropped: tuple[str, ...]
    """Effects the judge reported that its criterion may not move."""


def parse_finding(
    reply: ModelReply,
    *,
    subject: str,
    spec: CriterionSpec,
    as_of: date,
    sources: Collection[str],
) -> ParsedFinding:
    """A judge's reply as a finding about ``subject``. Raises :class:`ReplyError`."""
    if not reply.complete:
        raise ReplyError("the reply was cut short")
    if len(reply.text) > MAX_REPLY_CHARS:
        raise ReplyError("the reply is too long to be a finding")
    try:
        data: Any = json.loads(reply.text)
    except (ValueError, RecursionError):  # brackets nested thousands deep overflow the parser
        raise ReplyError("the reply is not JSON") from None
    if not isinstance(data, dict):
        raise ReplyError("the reply is not a JSON object")
    unknown = sorted(str(key) for key in data.keys() - _FROM_THE_MODEL - _FROM_THE_STEP)
    if unknown:
        raise ReplyError(f"the reply has fields a finding does not: {', '.join(unknown[:5])}")
    fields = {key: value for key, value in data.items() if key in _FROM_THE_MODEL}

    not_allowed = tuple(
        sorted(
            key
            for key in ("points_pct", "games_expected", "spread_pct", "upside_pct")
            if key not in spec.effects and fields.get(key) is not None
        )
    )
    for key in not_allowed:
        fields[key] = None

    cited = fields.get("evidence")
    if cited is None:
        cited = []
    if not isinstance(cited, list) or len(cited) > 200:
        raise ReplyError("evidence must be a list of links")
    known = set(sources)
    kept: dict[str, None] = {}
    dropped = 0
    for link in cited:
        text = link.strip() if isinstance(link, str) else ""
        if is_link(text) and text in known:
            kept.setdefault(text)
        else:
            dropped += 1
    fields["evidence"] = list(kept)[:MAX_EVIDENCE]
    summary = fields.get("summary")
    if isinstance(summary, str):
        # A page can carry terminal escape sequences and a model can copy them; the
        # summary is printed by `research checks` and shown to users.
        fields["summary"] = shorten(printable(summary))

    try:
        finding = Finding.model_validate(
            {**fields, "player_id": subject, "criterion": spec.criterion, "as_of": as_of}
        )
    except ValidationError as error:
        where = ", ".join(sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})[:5])
        raise ReplyError(f"the reply is not a valid finding ({where or 'shape'})") from None
    if finding.moves_anything and not finding.evidence:
        raise ReplyError("the finding moves the player but cites nothing from the source pack")
    return ParsedFinding(finding, evidence_dropped=dropped, effects_dropped=not_allowed)


MAX_OBJECTION_CHARS = 300


@dataclass(frozen=True)
class Review:
    """What a checker said of a finding's summary."""

    serious: tuple[str, ...]
    """Statements the finding's numbers or conclusion could rest on that the notes do
    not support. Any of these and the finding is given again."""
    minor: tuple[str, ...] = ()
    """Faults that leave the finding standing. Kept on file, and nothing more."""
    conceded: tuple[str, ...] = ()
    """Entries left out because they say the statement is supported and name no
    fault (see :func:`concedes`). Kept on file, so that someone can see afterwards
    whether one of them was a fault after all."""

    @property
    def notes(self) -> tuple[str, ...]:
        return (*self.serious, *self.minor)


_CONCEDES = re.compile(
    r"""(?:
        \b(?:is|are|so|and)\s+(?:thus\s+|therefore\s+|also\s+|fully\s+)?supported
            (?:\s+by\s+the\s+notes)?
      | \bmatch(?:es)?(?:\s+the\s+notes)?
      | \bconsistent(?:\s+with\s+the\s+notes)?
      | \b(?:is|are)\s+(?:correct|accurate)
      | \bnot\s+a\s+fact(?:ual)?\s+claim
      | \bis\s+(?:a\s+|the\s+reviewer's\s+)?judge?ment
      | [;,]\s*(?:so\s+)?(?:omitted|not\s+flagged|not\s+listed|no\s+objection|no\s+fault)
      | \bnotes\s+(?:do\s+)?support\s+(?:this|these|it|that)\b(?P<how>[^.;:]{0,80})
    )[\s.!"')]*$""",
    re.IGNORECASE | re.VERBOSE,
)
_DENIED = re.compile(r"(?:\bnot|n't|\bnever|\bno\s+longer|\bhardly|\bnor)\s*$", re.IGNORECASE)
_FAULT_CUE = re.compile(
    r"""(?:
        \b(?:but|however|though|although|while|whereas|except|only|instead|otherwise
            |yet|differs?|different|wrong|incorrect|unsupported|mistaken|missing)\b
      | \bno\s+(?:page|source|note|outlet)\b
      | \bnot\s+in\s+the\s+notes\b
      | \b(?:the\s+rest|everything\s+else|all\s+else)\b
    )""",
    re.IGNORECASE | re.VERBOSE,
)
_NOTES_SAY = re.compile(
    r"\bnotes\s+(?:say|give|name|call|list|show|have|put)\b(?!\s+(?:the\s+same|so)\b)",
    re.IGNORECASE,
)
_SO_FINE = re.compile(
    r"""(?:(?!;|\.\s+[A-Z]).)*?
        (?:,\s*(?:and\s+)?(?:so|which|thus|therefore|hence)\b
          |,\s*(?:consistent|supported|matching)\b)""",
    re.IGNORECASE | re.VERBOSE | re.DOTALL,
)
_HEDGED = re.compile(r"\b(?:not|never|nor|without)\b|n't", re.IGNORECASE)


def _set_against_the_notes(entry: str, end: int) -> bool:
    """Whether the entry, before its conceding end at ``end``, sets the summary
    against what the notes say and then moves on to something else: "says 12, the
    notes say 8; the yards figure is correct". "The notes say 12 games, so this is
    supported" does not: the same clause runs on to its verdict."""
    said = list(_NOTES_SAY.finditer(entry, 0, end))
    return bool(said) and _SO_FINE.match(entry, said[-1].end()) is None


def concedes(entry: str) -> bool:
    """Whether a checker's entry says the statement is fine and nothing else ("...,
    so this is supported", "which matches the notes", "this is judgment, not a fact
    claim").

    In the run of 2026-12-11 about one serious entry in four was like that: the
    checker walked through the summary, listed each statement and gave its verdict,
    and a program that counts entries as objections had findings given again for
    nothing. The prompt now forbids it; this catches what still comes.

    The entry must end by conceding, and four things keep it all the same: a
    denial just before the ending ("does not match", "is not supported"); a word
    earlier in the entry that marks a fault or a turn ("but", "only", "the rest",
    "no page says so"), since an entry can name a fault and then concede another
    part; the notes set against the summary with the concession in a later clause
    ("says 12, the notes say 8; the yards figure is correct"); and a denial inside
    "the notes support this ..." ("only for 2024, not for the season named"). It
    errs towards keeping: an objection kept by mistake costs one more answer, one
    dropped by mistake leaves a fault standing, and what is dropped is filed with
    the finding for someone to read."""
    found = _CONCEDES.search(entry)
    if found is None:
        return False
    before = entry[: found.start()]
    if _DENIED.search(before) is not None or _FAULT_CUE.search(before) is not None:
        return False
    if _set_against_the_notes(entry, found.start()):
        return False
    how = found.group("how") or ""
    return _FAULT_CUE.search(how) is None and _HEDGED.search(how) is None


def _statements(listed: object, field: str) -> tuple[str, ...]:
    if not isinstance(listed, list) or len(listed) > 200:
        raise ReplyError(f'"{field}" must be a list of statements')
    kept: dict[str, None] = {}
    for one in listed:
        if not isinstance(one, str):
            raise ReplyError(f'"{field}" must be a list of statements')
        line = " ".join("".join(ch if ch.isprintable() else " " for ch in one).split())
        if line:
            kept.setdefault(shorten(line, MAX_OBJECTION_CHARS))
    return tuple(kept)[:MAX_OBJECTIONS]


def parse_review(reply: ModelReply) -> Review:
    """A checker's reply as the statements it objects to, each one line: none means
    the finding's summary stands. Raises :class:`ReplyError`.

    The serious objections go into the judge's next prompt and all of them are
    stored, so each is cut to one printable line of a fixed length, and only the
    first few of each kind are kept. A reply without "minor" has none (a checker
    that sorts nothing is read as calling everything serious)."""
    if not reply.complete:
        raise ReplyError("the reply was cut short")
    if len(reply.text) > MAX_REPLY_CHARS:
        raise ReplyError("the reply is too long to be a check")
    try:
        data: Any = json.loads(reply.text)
    except (ValueError, RecursionError):
        raise ReplyError("the reply is not JSON") from None
    if not isinstance(data, dict) or not {"unsupported"} <= set(data) <= {"unsupported", "minor"}:
        raise ReplyError('the reply is not an object with the fields "unsupported" and "minor"')
    listed = _statements(data["unsupported"], "unsupported")
    also = tuple(one for one in _statements(data.get("minor", []), "minor") if one not in listed)
    serious = tuple(one for one in listed if not concedes(one))
    minor = tuple(one for one in also if not concedes(one))
    conceded = tuple(one for one in (*listed, *also) if concedes(one))
    return Review(serious, minor, conceded)


__all__ = [
    "MAX_OBJECTION_CHARS",
    "ModelCallError",
    "ModelClient",
    "ModelReply",
    "ModelRequest",
    "ParsedFinding",
    "Prompt",
    "PromptBook",
    "ReplyError",
    "Review",
    "concedes",
    "parse_finding",
    "parse_review",
]
