"""An append-only, hash-chained log of what was fetched and when.

The 2027 test of the news layer is only fair if nothing that explains a result could have
been added afterwards. So:

* every fetch adds one line to ``evidence.jsonl``: source, URL, fetch time (UTC), the
  sha256 and size of the body, the file holding it, and ``prev``, the hash of the line
  before. A line's own ``hash`` covers all its other fields, so changing, removing or
  reordering any earlier line breaks every hash after it;
* the body is kept as it came, gzipped, under ``raw/<first two hex>/<sha256>.gz`` (named
  by its content, so an identical body is stored once). A body identical to the source's
  last one is not stored again: its line says ``unchanged`` and names the earlier file,
  so the log still shows the source had not moved that day;
* ``digests.jsonl`` holds a checkpoint a day: the chain's head hash at that moment. A
  checkpoint can be copied anywhere outside this store (a commit message, an email) and
  then proves the log up to it was not rewritten;
* ``verify`` re-hashes everything.

Every line ends in a newline, so a bad last line without one can only be an append cut
off by a crash: it is ignored on reading and cut before the next line is written. A bad
line anywhere else is damage and stops the run.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import itertools
import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from cryptography import x509

from ontheclock.adapters.sleeper.snapshots import SnapshotError, exclusive_lock
from ontheclock.news.anchor import (
    ANCHOR_DIR,
    ANCHORS,
    AUTHORITIES,
    MAX_SKEW,
    Anchor,
    AnchorError,
    check_answer,
    imprint_of,
)
from ontheclock.news.trust import check_signature, pinned_roots

GENESIS = "0" * 64
LOG = "evidence.jsonl"
DIGESTS = "digests.jsonl"
LOCK = ".evidence.lock"
ROOTS = "roots"
MAX_LOG_BYTES = 200_000_000
MAX_LINE_BYTES = 64_000
MAX_BODY_BYTES = 600_000_000
_HEX = re.compile(r"[0-9a-f]{64}")
_SOURCE = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")


class EvidenceError(Exception):
    """A log, file or fetch the store cannot use."""


def _check_time(stamped: datetime, record: Record, now: datetime) -> None:
    """A stamp cannot be older than the line it covers, nor from the future."""
    if stamped < record.fetched_at - MAX_SKEW:
        raise AnchorError("it is older than the line it stamps")
    if stamped > now + MAX_SKEW:
        raise AnchorError("it is dated in the future")


def _anchor_order(anchors: list[Anchor]) -> list[str]:
    """A later line cannot have been stamped before an earlier one."""
    out: list[str] = []
    ordered = sorted(anchors, key=lambda a: a.seq)
    for before, after in itertools.pairwise(ordered):
        if after.gen_time < before.gen_time - MAX_SKEW:
            out.append(f"anchor for seq {after.seq} is dated before the one for seq {before.seq}")
    return out


def _anchor_notes(
    records: list[Record], anchors: list[Anchor], verified: list[Anchor]
) -> list[str]:
    """Only an anchor whose signature was checked and good is called a stamp."""
    if not records:
        return []
    if not anchors:
        return ["no timestamp anchors: only a checkpoint copied out proves anything"]
    notes: list[str] = []
    if verified:
        latest = max(verified, key=lambda a: a.gen_time)
        notes.append(
            f"{len(verified)} signature-checked timestamp anchor(s); latest covers seq "
            f"{latest.seq}, stamped {latest.gen_time:%Y-%m-%d %H:%M} UTC by {latest.authority}"
        )
    else:
        notes.append(
            "no timestamp anchor is signature-checked: nothing here proves the log was not "
            "rewritten (only a checkpoint copied out does)"
        )
    if len(verified) < len(anchors):
        notes.append(
            f"{len(anchors) - len(verified)} anchor(s) NOT signature-checked or not good: no "
            "pinned root for that authority here (run `ontheclock news collect` once with "
            "network access to fetch it), or a problem listed above"
        )
    return notes


def _parse_anchor(line: str) -> Anchor:
    try:
        anchor = Anchor.from_json(line)
    except AnchorError as exc:
        raise EvidenceError(str(exc)) from None
    if anchor.to_json() != line:
        raise EvidenceError(f"anchor line is not exactly what the store writes: {line[:60]!r}")
    return anchor


def _utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        raise ValueError("times must carry a time zone")
    return when.astimezone(UTC)


def _hash(fields: dict[str, Any]) -> str:
    text = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Record:
    seq: int
    source: str
    url: str
    fetched_at: datetime
    sha256: str
    size: int
    status: Literal["saved", "unchanged"]
    file: str
    prev: str
    hash: str

    def fields(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "source": self.source,
            "url": self.url,
            "fetchedAt": self.fetched_at.isoformat(),
            "sha256": self.sha256,
            "size": self.size,
            "status": self.status,
            "file": self.file,
            "prev": self.prev,
        }

    def to_json(self) -> str:
        return json.dumps({**self.fields(), "hash": self.hash}, sort_keys=True)

    @classmethod
    def build(cls, **fields: Any) -> Record:
        record = cls(hash="", **fields)
        return cls(**{**record.__dict__, "hash": _hash(record.fields())})

    @classmethod
    def from_json(cls, line: str) -> Record:
        try:
            raw = json.loads(line)
            record = cls(
                seq=int(raw["seq"]),
                source=str(raw["source"]),
                url=str(raw["url"]),
                fetched_at=_utc(datetime.fromisoformat(raw["fetchedAt"])),
                sha256=str(raw["sha256"]),
                size=int(raw["size"]),
                status=raw["status"],
                file=str(raw["file"]),
                prev=str(raw["prev"]),
                hash=str(raw["hash"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise EvidenceError(f"bad log line: {line[:80]!r}") from exc
        if (
            record.status not in ("saved", "unchanged")
            or not _HEX.fullmatch(record.sha256)
            or not _HEX.fullmatch(record.prev)
            or not _HEX.fullmatch(record.hash)
            or not _SOURCE.fullmatch(record.source)
            or record.seq < 1
            or record.size < 0
        ):
            raise EvidenceError(f"bad log line: {line[:80]!r}")
        return record


@dataclass(frozen=True)
class Digest:
    day: date
    through_seq: int
    head_hash: str
    prev: str
    hash: str

    def fields(self) -> dict[str, Any]:
        return {
            "day": self.day.isoformat(),
            "throughSeq": self.through_seq,
            "headHash": self.head_hash,
            "prev": self.prev,
        }

    def to_json(self) -> str:
        return json.dumps({**self.fields(), "hash": self.hash}, sort_keys=True)

    @classmethod
    def build(cls, day: date, through_seq: int, head_hash: str, prev: str) -> Digest:
        fields = {
            "day": day.isoformat(),
            "throughSeq": through_seq,
            "headHash": head_hash,
            "prev": prev,
        }
        return cls(day, through_seq, head_hash, prev, _hash(fields))

    @classmethod
    def from_json(cls, line: str) -> Digest:
        try:
            raw = json.loads(line)
            digest = cls(
                day=date.fromisoformat(raw["day"]),
                through_seq=int(raw["throughSeq"]),
                head_hash=str(raw["headHash"]),
                prev=str(raw["prev"]),
                hash=str(raw["hash"]),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise EvidenceError(f"bad digest line: {line[:80]!r}") from exc
        if not all(_HEX.fullmatch(h) for h in (digest.head_hash, digest.prev, digest.hash)):
            raise EvidenceError(f"bad digest line: {line[:80]!r}")
        return digest


@dataclass(frozen=True)
class Report:
    problems: list[str]
    notes: list[str]


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    @property
    def log(self) -> Path:
        return self.root / LOG

    @property
    def digests_file(self) -> Path:
        return self.root / DIGESTS

    def locked(self) -> contextlib.AbstractContextManager[None]:
        return exclusive_lock(self.root, LOCK, what="evidence run")

    # ------------------------------------------------------------------ reading

    def _lines(self, path: Path) -> Iterator[tuple[str, bool]]:
        """(line, is_last_without_newline) for a log file; nothing if it is missing."""
        if not path.exists():
            return
        if path.stat().st_size > MAX_LOG_BYTES:
            raise EvidenceError(f"{path} is too large to be a log")
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        for number, line in enumerate(lines, start=1):
            if line.strip():
                yield line, number == len(lines) and not text.endswith("\n")

    def _parsed_records(self) -> tuple[list[tuple[Record, str]], bool]:
        """Each record with the line it came from, and whether a cut-off last line was
        ignored."""
        out: list[tuple[Record, str]] = []
        cut_off = False
        for line, cut in self._lines(self.log):
            try:
                out.append((Record.from_json(line), line))
            except EvidenceError:
                if cut:
                    cut_off = True
                    continue  # an append a crash cut off
                raise
        return out, cut_off

    def records(self) -> list[Record]:
        return [record for record, _ in self._parsed_records()[0]]

    def _parsed_digests(self) -> tuple[list[tuple[Digest, str]], bool]:
        out: list[tuple[Digest, str]] = []
        cut_off = False
        for line, cut in self._lines(self.digests_file):
            try:
                out.append((Digest.from_json(line), line))
            except EvidenceError:
                if cut:
                    cut_off = True
                    continue
                raise
        return out, cut_off

    def digests(self) -> list[Digest]:
        return [digest for digest, _ in self._parsed_digests()[0]]

    def last(self, source: str) -> Record | None:
        mine = [r for r in self.records() if r.source == source]
        return mine[-1] if mine else None

    def load(self, record: Record) -> bytes:
        path = (self.root / record.file).resolve()
        if self.root.resolve() not in path.parents:
            raise EvidenceError(f"{record.file} is outside the evidence folder")
        try:
            with gzip.open(path, "rb") as handle:
                body = handle.read(MAX_BODY_BYTES + 1)
        except (OSError, EOFError) as exc:
            raise EvidenceError(f"{record.file} cannot be read: {exc}") from exc
        if len(body) > MAX_BODY_BYTES or hashlib.sha256(body).hexdigest() != record.sha256:
            raise EvidenceError(f"{record.file} does not match its log line")
        return body

    # ------------------------------------------------------------------ writing

    def append(self, source: str, url: str, body: bytes, fetched_at: datetime) -> Record:
        """Keep ``body`` (unless it equals the source's last one) and add its log line."""
        if not _SOURCE.fullmatch(source):
            raise ValueError(f"not a source id: {source!r}")
        fetched_at = _utc(fetched_at)
        records = self.records()
        head = records[-1] if records else None
        if head is not None and fetched_at < head.fetched_at:
            raise EvidenceError("the clock moved back: a fetch cannot be older than the log")
        digest = hashlib.sha256(body).hexdigest()
        mine = [r for r in records if r.source == source]
        if mine and mine[-1].sha256 == digest:
            status: Literal["saved", "unchanged"] = "unchanged"
            file = mine[-1].file
        else:
            status = "saved"
            file = f"raw/{digest[:2]}/{digest}.gz"
            self._write_body(self.root / file, body)
        record = Record.build(
            seq=(head.seq + 1) if head else 1,
            source=source,
            url=url,
            fetched_at=fetched_at,
            sha256=digest,
            size=len(body),
            status=status,
            file=file,
            prev=head.hash if head else GENESIS,
        )
        self._append_line(self.log, record.to_json(), Record.from_json)
        return record

    def checkpoint(self, day: date) -> Digest:
        """Add today's digest: the head of the chain now. One already written for this
        head is returned as it is."""
        records = self.records()
        digests = self.digests()
        through = records[-1].seq if records else 0
        head = records[-1].hash if records else GENESIS
        if digests and digests[-1].through_seq == through and digests[-1].head_hash == head:
            return digests[-1]
        digest = Digest.build(day, through, head, digests[-1].hash if digests else GENESIS)
        self._append_line(self.digests_file, digest.to_json(), Digest.from_json)
        return digest

    # ------------------------------------------------------------------ anchors

    def anchors(self) -> tuple[list[Anchor], bool]:
        """The stamped heads, and whether a cut-off last line was ignored."""
        out: list[Anchor] = []
        cut_off = False
        for line, cut in self._lines(self.root / ANCHORS):
            try:
                out.append(_parse_anchor(line))
            except EvidenceError:
                if not cut:
                    raise
                cut_off = True
        return out, cut_off

    def add_anchor(self, anchor: Anchor, answer: bytes) -> None:
        """Keep a signed answer and the line that names it (the answer first, so a line
        never points at a file that is not there)."""
        target = self.root / anchor.file
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        try:
            with part.open("wb") as handle:
                handle.write(answer)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
        self._append_line(self.root / ANCHORS, anchor.to_json(), _parse_anchor)

    def _trusted_roots(self) -> tuple[dict[str, Sequence[x509.Certificate]], list[str]]:
        """The pinned roots of each authority that has one here, and problems with roots."""
        roots: dict[str, Sequence[x509.Certificate]] = {}
        problems: list[str] = []
        for authority in AUTHORITIES:
            try:
                found = pinned_roots(authority, self.root / ROOTS)
            except AnchorError as exc:
                problems.append(str(exc))
                continue
            if found is not None:
                roots[authority.name] = found
        return roots, problems

    def _check_anchors(
        self,
        records: list[Record],
        trust: Mapping[str, Sequence[x509.Certificate]] | None,
        now: datetime,
    ) -> tuple[list[str], list[str]]:
        roots, problems = (dict(trust), []) if trust is not None else self._trusted_roots()
        notes: list[str] = []
        try:
            anchors, cut_off = self.anchors()
        except EvidenceError as exc:
            return [*problems, str(exc)], notes
        if cut_off:
            notes.append(f"the last line of {ANCHORS} is cut off and was ignored")
        verified: list[Anchor] = []
        for anchor in anchors:
            found, checked = self._check_anchor(anchor, records, roots.get(anchor.authority), now)
            problems += found
            if checked and not found:
                verified.append(anchor)
        problems += _anchor_order(anchors)
        return problems, notes + _anchor_notes(records, anchors, verified)

    def _check_anchor(
        self,
        anchor: Anchor,
        records: list[Record],
        roots: Sequence[x509.Certificate] | None,
        now: datetime,
    ) -> tuple[list[str], bool]:
        """(problems, whether the authority's signature was checked)."""
        name = f"anchor {anchor.authority} for seq {anchor.seq}"
        if not 1 <= anchor.seq <= len(records) or records[anchor.seq - 1].hash != anchor.head:
            return [f"{name}: the log no longer holds that line"], False
        path = self.root / anchor.file
        if anchor.file != f"{ANCHOR_DIR}/{anchor.seq}-{anchor.authority}.tsr" or not path.is_file():
            return [f"{name}: the signed answer is missing"], False
        answer = path.read_bytes()
        if hashlib.sha256(answer).hexdigest() != anchor.sha256:
            return [f"{name}: the signed answer was changed"], False
        try:
            stamp = check_answer(answer, imprint_of(anchor.seq, anchor.head))
            if stamp.gen_time != anchor.gen_time:
                raise AnchorError("the time on the line is not the time in the answer")
            _check_time(stamp.gen_time, records[anchor.seq - 1], now)
            if roots is not None:
                check_signature(answer, roots, stamp.gen_time)
        except AnchorError as exc:
            return [f"{name}: {exc}"], roots is not None
        return [], roots is not None

    def _write_body(self, target: Path, body: bytes) -> None:
        if target.exists():
            return  # the same bytes, kept for another source or an earlier day
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        try:
            with part.open("wb") as handle:
                with gzip.GzipFile(fileobj=handle, mode="wb", mtime=0) as zipped:
                    zipped.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)

    def _append_line(self, path: Path, line: str, parse: Any) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with path.open("a+b") as handle:
            end = handle.seek(0, os.SEEK_END)
            if end:
                handle.seek(max(0, end - MAX_LINE_BYTES))
                tail = handle.read()
                if not tail.endswith(b"\n"):
                    start = tail.rfind(b"\n") + 1
                    if start == 0 and end > len(tail):
                        raise EvidenceError(f"{path} ends in a line too long to be one")
                    try:
                        parse(tail[start:].decode("utf-8", errors="replace"))
                    except EvidenceError:
                        handle.truncate(end - len(tail) + start)
                    else:
                        handle.write(b"\n")
            handle.write((line + "\n").encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())

    # ------------------------------------------------------------------ checking

    def verify(
        self,
        *,
        expect: tuple[int, str] | None = None,
        recent: int | None = None,
        trust: Mapping[str, Sequence[x509.Certificate]] | None = None,
        now: datetime | None = None,
    ) -> Report:
        """Every problem found: a broken chain, a line that is not exactly what the store
        writes, a changed or missing body, a checkpoint that no longer matches the log.
        ``expect`` is a checkpoint copied out earlier, ``(seq, hash)``: the log must still
        hold that line. ``recent`` re-reads only the bodies of the last N lines (the chain
        and the checkpoints are always checked in full). Notes are things worth knowing
        that are not damage."""
        problems: list[str] = []
        notes: list[str] = []
        try:
            parsed, log_cut = self._parsed_records()
            digest_lines, digests_cut = self._parsed_digests()
        except (EvidenceError, SnapshotError, OSError) as exc:
            return Report([str(exc)], [])
        records = [r for r, _ in parsed]
        prev = GENESIS
        for number, (record, line) in enumerate(parsed, start=1):
            problems += self._check_record(record, line, number, prev)
            prev = record.hash
            if recent is None or number > len(parsed) - recent:
                try:
                    self.load(record)
                except EvidenceError as exc:
                    problems.append(f"seq {record.seq}: {exc}")
        problems += self._check_digests(records, digest_lines)
        anchor_problems, anchor_notes = self._check_anchors(
            records, trust, now or datetime.now(UTC)
        )
        problems += anchor_problems
        if expect is not None:
            seq, digest = expect
            if not 1 <= seq <= len(records) or records[seq - 1].hash != digest:
                problems.append(f"the log does not hold the checkpoint {seq}:{digest}")
        if log_cut:
            notes.append(f"the last line of {LOG} is cut off and was ignored (a crash mid-write?)")
        if digests_cut:
            notes.append(f"the last line of {DIGESTS} is cut off and was ignored")
        if records and not digest_lines:
            notes.append("no checkpoints: nothing here proves the log was not rewritten")
        if recent is not None and len(parsed) > recent:
            notes.append(f"bodies checked for the last {recent} of {len(parsed)} lines only")
        return Report(problems, notes + anchor_notes)

    @staticmethod
    def _check_record(record: Record, line: str, number: int, prev: str) -> list[str]:
        problems: list[str] = []
        if record.seq != number:
            problems.append(f"line {number}: seq is {record.seq}")
        if record.prev != prev:
            problems.append(f"seq {record.seq}: prev does not match the line before")
        if record.hash != _hash(record.fields()):
            problems.append(f"seq {record.seq}: hash does not match its fields")
        if line != record.to_json():
            problems.append(f"seq {record.seq}: the line is not exactly what the store writes")
        return problems

    @staticmethod
    def _check_digests(records: list[Record], digests: list[tuple[Digest, str]]) -> list[str]:
        problems: list[str] = []
        prev_digest = GENESIS
        for digest, line in digests:
            if digest.prev != prev_digest:
                problems.append(f"digest {digest.day}: prev does not match the digest before")
            if digest.hash != _hash(digest.fields()):
                problems.append(f"digest {digest.day}: hash does not match its fields")
            if line != digest.to_json():
                problems.append(
                    f"digest {digest.day}: the line is not exactly what the store writes"
                )
            if not 0 <= digest.through_seq <= len(records):
                problems.append(
                    f"digest {digest.day}: the log is shorter than it (seq {digest.through_seq})"
                )
            else:
                expected = records[digest.through_seq - 1].hash if digest.through_seq else GENESIS
                if digest.head_hash != expected:
                    problems.append(f"digest {digest.day}: the log no longer matches it")
            prev_digest = digest.hash
        return problems
