"""The research cache: source packs, findings and run reports, as files.

::

    <root>/<season>/packs/<player>.json               one source pack per player
    <root>/<season>/findings/<player>/<criterion>.json
    <root>/<season>/findings/team_<TEAM>/<criterion>.json   judged once for the team
    <root>/runs/<run id>.json                         what each run did and spent

A **source pack** is what one gathering call found out about a player: text sorted by
criterion, and the pages it came from. Gathering (the searching) is the expensive
half of research, so packs are kept and a judge prompt can be changed and rerun on the
same packs.

Every file is written whole to a temporary name and renamed into place, so a run that
dies never leaves half a file. A file that cannot be read back (cut short, edited by
hand, from a different version) counts as missing: the worst that happens is that the
work is done again.

Names of files come from ids that are checked against a strict pattern first. Nothing
read from a model or from the web ever reaches a path.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Collection, Iterable, Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from ontheclock.valuation.findings import Finding

log = logging.getLogger(__name__)

PLAYER_ID = re.compile(r"^[a-z]{2,12}:[A-Za-z0-9_-]{1,40}$")
TEAM = re.compile(r"^[A-Z]{2,4}$")
SEASON = re.compile(r"^[0-9]{4}$")
CRITERION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
_URL = re.compile(r"^https?://[^\s<>\"']{1,490}$")

MAX_PACK_CHARS = 80_000
MAX_MODEL_NAME = 80
MAX_OBJECTIONS = 5
"""Objections a checker may raise against one finding; more are cut off."""
MAX_OBJECTION_NOTE = 320
"""Characters of one stored objection (the client cuts them shorter)."""
MAX_SOURCES = 80
MAX_FILE_BYTES = 2_000_000
"""No file this code writes is near this size; a larger one is not ours."""


def is_link(value: str) -> bool:
    """A plain http(s) address without spaces or quotes."""
    return bool(_URL.fullmatch(value))


def _links(values: tuple[str, ...]) -> tuple[str, ...]:
    for value in values:
        if not is_link(value):
            raise ValueError("sources must be http(s) links")
    return values


def _player_id(value: str) -> str:
    """Ids look like ``sleeper:4046``. ``team:`` is not a platform: ``team:KC`` is the
    subject a team's own finding is stored under, and no player may share it."""
    if not PLAYER_ID.fullmatch(value) or value.startswith("team:"):
        raise ValueError(f"not a player id: {value!r}")
    return value


PlayerId = Annotated[str, AfterValidator(_player_id)]


def team_subject(team: str) -> str:
    """The id a team's own finding is stored under (``team:KC``)."""
    if not TEAM.fullmatch(team):
        raise ValueError(f"not a team code: {team!r}")
    return f"team:{team}"


class SourcePack(BaseModel):
    """What one gathering call found about one player."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    player_id: PlayerId
    name: str = Field(min_length=1, max_length=120)
    team: str | None = Field(default=None, pattern=TEAM.pattern)
    season: str = Field(pattern=SEASON.pattern)
    text: str = Field(min_length=1, max_length=MAX_PACK_CHARS)
    sources: Annotated[tuple[str, ...], AfterValidator(_links)] = Field(
        default=(), max_length=MAX_SOURCES
    )
    """The pages the text came from. A finding may only cite these."""
    gathered_at: datetime
    model: str = Field(min_length=1, max_length=MAX_MODEL_NAME)
    prompt_version: str = Field(min_length=1, max_length=40)
    cut: bool = False
    """The reply ran into its output limit (or the size a pack may be), so the notes
    stop early and their last sections may be missing. Kept all the same: the
    searching was paid for. Judges are told, and the run's report counts them."""

    @property
    def digest(self) -> str:
        """Changes when the text or the sources do. A finding remembers the digest of
        the pack it was judged from."""
        body = json.dumps([self.text, sorted(self.sources)], ensure_ascii=False)
        return hashlib.sha256(body.encode()).hexdigest()


def packs_digest(packs: Iterable[SourcePack]) -> str:
    """One digest for a set of packs (a team's), whatever order they come in."""
    lines = sorted(f"{pack.player_id}={pack.digest}" for pack in packs)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


class StoredFinding(BaseModel):
    """A finding and where it came from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    finding: Finding
    model: str = Field(min_length=1, max_length=MAX_MODEL_NAME)
    judged_at: datetime
    pack_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    prompt_version: str = Field(min_length=1, max_length=40)
    escalated: bool = False
    """True when a stronger model replaced the first judge's finding."""
    first_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    """The first judge's confidence, when the finding was escalated."""
    evidence_dropped: int = Field(default=0, ge=0)
    """Links the judge cited that are not in the source pack, and so were removed."""
    reviewed: bool = False
    """True when a checker has read the finding's summary against the notes."""
    objections: int = Field(default=0, ge=0, le=MAX_OBJECTIONS)
    """Statements the checker found the notes do not support."""
    revised: bool = False
    """True when the judge gave the finding again after objections. A finding with
    objections that was not revised (the second try failed) is the one objected to."""
    minor_objections: int = Field(default=0, ge=0, le=MAX_OBJECTIONS)
    """Statements the checker faulted without calling the finding into question (a
    source named loosely, a date left off). They are kept and counted, and the
    finding is not given again for them."""
    objection_notes: tuple[
        Annotated[str, Field(min_length=1, max_length=MAX_OBJECTION_NOTE)], ...
    ] = Field(default=(), max_length=2 * MAX_OBJECTIONS)
    """What the checker said, the serious objections first: without the words, nobody
    can tell afterwards whether the checker was right."""
    conceded_notes: tuple[
        Annotated[str, Field(min_length=1, max_length=MAX_OBJECTION_NOTE)], ...
    ] = Field(default=(), max_length=2 * MAX_OBJECTIONS)
    """Entries of the checker's that were not counted as objections, because they
    say the statement is supported. Nothing acts on them: they are here so that a
    fault dropped by mistake can be found by reading."""
    before_revision: Finding | None = None
    """The finding as first given, when it was given again: what the checker read."""

    @property
    def disputed(self) -> bool:
        """The checker objected and no corrected finding replaced this one. Its numbers
        may rest on a misread fact, so nothing applies it until a run has checked it
        again."""
        return self.reviewed and self.objections > 0 and not self.revised

    def fresh_for(self, pack_digest: str, prompt_version: str) -> bool:
        return self.pack_digest == pack_digest and self.prompt_version == prompt_version


def _subject_dir(subject: str) -> str:
    """The folder name for a player id or a team subject."""
    if subject.startswith("team:"):
        team = subject.removeprefix("team:")
        if not TEAM.fullmatch(team):
            raise ValueError(f"not a team code: {team!r}")
        return f"team_{team}"
    return _player_id(subject).replace(":", "_")


def _checked(pattern: re.Pattern[str], value: str, what: str) -> str:
    if not pattern.fullmatch(value):
        raise ValueError(f"not a {what}: {value!r}")
    return value


class ResearchStore:
    """The cache under one folder."""

    def __init__(self, root: Path) -> None:
        self.root = root

    # ------------------------------------------------------------------ paths

    def _season(self, season: str) -> Path:
        return self.root / _checked(SEASON, season, "season")

    def _pack_path(self, season: str, player_id: str) -> Path:
        name = _player_id(player_id).replace(":", "_")
        return self._season(season) / "packs" / f"{name}.json"

    def _finding_path(self, season: str, subject: str, criterion: str) -> Path:
        name = _checked(CRITERION, criterion, "criterion")
        return self._season(season) / "findings" / _subject_dir(subject) / f"{name}.json"

    # ------------------------------------------------------------------ packs

    def pack(self, season: str, player_id: str) -> SourcePack | None:
        data = _read(self._pack_path(season, player_id))
        if data is None:
            return None
        try:
            pack = SourcePack.model_validate(data)
        except ValidationError:
            log.warning("the stored source pack for %s cannot be read; ignoring it", player_id)
            return None
        if pack.player_id != player_id or pack.season != season:
            log.warning("the stored source pack for %s is filed in the wrong place", player_id)
            return None
        return pack

    def save_pack(self, pack: SourcePack) -> None:
        _write(self._pack_path(pack.season, pack.player_id), pack.model_dump(mode="json"))

    # --------------------------------------------------------------- findings

    def finding(self, season: str, subject: str, criterion: str) -> StoredFinding | None:
        """The stored finding about a player (or a ``team:XX`` subject)."""
        data = _read(self._finding_path(season, subject, criterion))
        if data is None:
            return None
        try:
            stored = StoredFinding.model_validate(data)
        except ValidationError:
            log.warning("the stored %s finding for %s cannot be read", criterion, subject)
            return None
        if stored.finding.player_id != subject or stored.finding.criterion != criterion:
            log.warning(
                "the stored %s finding for %s is filed in the wrong place", criterion, subject
            )
            return None
        return stored

    def save_finding(self, season: str, stored: StoredFinding) -> None:
        path = self._finding_path(season, stored.finding.player_id, stored.finding.criterion)
        _write(path, stored.model_dump(mode="json"))

    def findings(self, season: str) -> list[Finding]:
        """Every stored finding about a player for the season, in a fixed order. Team
        subjects are left out: each team finding was also filed under its players."""
        return [stored.finding for stored in self._filed(season)]

    def stored_findings(self, season: str) -> list[StoredFinding]:
        """The same findings with where each came from and what its checker said."""
        return list(self._filed(season))

    def current_findings(
        self, season: str, judge_version: str, team_criteria: Collection[str] = ()
    ) -> tuple[list[Finding], int, int]:
        """The stored findings a run with ``judge_version`` would not judge again, how
        many others were left out as stale, and how many as disputed.

        A disputed finding is a current one the checker objected to and that was not
        given again (``StoredFinding.disputed``). The next run checks it once more.

        A finding is stale when it was judged with another version of the judge's
        prompt, or from notes that have since been gathered again (its player has no
        pack, or a different one). The second test cannot be made for the criteria in
        ``team_criteria``: those are judged from several players' packs at once and
        only the run's plan knows which, so for them the version alone decides.
        """
        current: list[Finding] = []
        stale = disputed = 0
        digests: dict[str, str | None] = {}
        for stored in self._filed(season):
            finding = stored.finding
            fresh = stored.prompt_version == judge_version
            if fresh and finding.criterion not in team_criteria:
                if finding.player_id not in digests:
                    pack = self.pack(season, finding.player_id)
                    digests[finding.player_id] = pack.digest if pack is not None else None
                fresh = stored.pack_digest == digests[finding.player_id]
            if not fresh:
                stale += 1
            elif stored.disputed:
                disputed += 1
            else:
                current.append(finding)
        return current, stale, disputed

    def unreadable_findings(self, season: str) -> int:
        """How many finding files about players are filed for the season and cannot be
        used: damaged, of another shape, or filed in the wrong place. ``findings``
        passes over them, so a comparison of two folders has to say they exist."""
        skipped: list[str] = []
        for _ in self._filed(season, skipped):
            pass
        return len(skipped)

    def _filed(self, season: str, skipped: list[str] | None = None) -> Iterator[StoredFinding]:
        folder = self._season(season) / "findings"
        if not folder.is_dir():
            return
        for subject_dir in sorted(folder.iterdir()):
            if not subject_dir.is_dir() or subject_dir.name.startswith("team_"):
                continue
            for path in sorted(subject_dir.glob("*.json")):
                data = _read(path)
                if data is None:
                    if skipped is not None:
                        skipped.append(path.name)
                    continue
                try:
                    stored = StoredFinding.model_validate(data)
                except ValidationError:
                    log.warning("the stored finding %s cannot be read; ignoring it", path.name)
                    if skipped is not None:
                        skipped.append(path.name)
                    continue
                filed = (
                    _subject_dir_or_none(stored.finding.player_id) == subject_dir.name
                    and stored.finding.criterion == path.stem
                )
                if filed:
                    yield stored
                elif skipped is not None:
                    skipped.append(path.name)

    # ------------------------------------------------------------------- runs

    def save_run(self, run_id: str, report: dict[str, Any]) -> Path:
        path = self.root / "runs" / f"{_checked(RUN_ID, run_id, 'run id')}.json"
        _write(path, report)
        return path

    def run(self, run_id: str) -> dict[str, Any] | None:
        """A run's saved report, or ``None`` if there is none that can be read."""
        saved = _read(self.root / "runs" / f"{_checked(RUN_ID, run_id, 'run id')}.json")
        return saved if isinstance(saved, dict) else None


def _subject_dir_or_none(subject: str) -> str | None:
    try:
        return _subject_dir(subject)
    except ValueError:
        return None


def _read(path: Path) -> Any | None:
    """The file's JSON, or ``None`` if it is missing, too large or not JSON."""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            log.warning("%s is too large to be a research file; ignoring it", path.name)
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        log.warning("%s cannot be read; ignoring it", path.name)
        return None


def _write(path: Path, data: Any) -> None:
    """Write the whole file under a temporary name, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=1)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def unique_links(values: Sequence[str], limit: int = MAX_SOURCES) -> tuple[str, ...]:
    """The well-formed links among ``values``, first come first, without repeats."""
    seen: dict[str, None] = {}
    for value in values:
        link = value.strip() if isinstance(value, str) else ""
        if is_link(link) and link not in seen:
            seen[link] = None
            if len(seen) == limit:
                break
    return tuple(seen)


__all__ = [
    "MAX_MODEL_NAME",
    "MAX_OBJECTIONS",
    "MAX_PACK_CHARS",
    "MAX_SOURCES",
    "PlayerId",
    "ResearchStore",
    "SourcePack",
    "StoredFinding",
    "is_link",
    "packs_digest",
    "team_subject",
    "unique_links",
]
