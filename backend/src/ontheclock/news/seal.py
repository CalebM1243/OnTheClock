"""Seal the forecasts of a prospective test before anyone knows the outcome (#426).

A test has two times. The **cutoff** is the last moment of information the arms may use; the
**deadline** is when the seal must exist, before the first kickoff. ``seal`` keeps a copy of
each arm's output, and of the support files the protocol freezes with them (effect map,
prompt, player list, model id), under ``seals/`` in the evidence folder, and adds a
*manifest* to the evidence log: both times, the time of sealing, and each file's name, role,
size and sha256. No forecast rows go into the log or the printed block (some arms hold
licensed numbers), only digests. The log's head is then stamped by the timestamp
authorities, so the manifest is covered by the same outside proof as the evidence itself.

``seal`` refuses a seal before the cutoff or after the deadline, a second seal for the same
cutoff (so nobody can seal several versions and choose later), and a missing, unexpected or
empty arm. ``verify_seals`` re-reads everything: a changed, missing or added file, or a
manifest that does not match its log line, is a problem.

A seal's times are whatever the sealer typed, so ``verify_seals`` is also given the
**protocol's** pairs of cutoff and deadline: every seal in the folder must carry one of
those cutoffs with its deadline, and each cutoff must be sealed exactly once. Without them, or
without a signature-checked stamp dated by the deadline, a seal is **not proven**, which
never passes. A second evidence folder is outside what any tool can see: the printed block
has to be committed before the deadline.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from cryptography import x509

from ontheclock.adapters.sleeper.snapshots import SnapshotError
from ontheclock.news.anchor import (
    ANCHOR_DIR,
    Anchor,
    AnchorError,
    Authority,
    check_answer,
    imprint_of,
)
from ontheclock.news.collect import collect
from ontheclock.news.evidence import ROOTS, EvidenceError, EvidenceStore, Record
from ontheclock.news.fetch import Fetcher
from ontheclock.news.trust import check_signature, pinned_roots

SOURCE = "seal"
SEAL_DIR = "seals"
MAX_ARM_BYTES = 100_000_000
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ROLES = ("arm", "support")


class SealRefusedError(EvidenceError):
    """A seal that must not be made."""


@dataclass(frozen=True)
class Entry:
    name: str
    role: str
    """``arm`` (a forecast to score) or ``support`` (frozen with them)."""
    sha256: str
    size: int


@dataclass(frozen=True)
class Manifest:
    cutoff: datetime
    deadline: datetime
    sealed_at: datetime
    files: tuple[Entry, ...]

    @property
    def arms(self) -> tuple[Entry, ...]:
        return tuple(f for f in self.files if f.role == "arm")

    def body(self) -> bytes:
        return json.dumps(
            {
                "version": 1,
                "cutoff": self.cutoff.isoformat(),
                "deadline": self.deadline.isoformat(),
                "sealedAt": self.sealed_at.isoformat(),
                "files": [
                    {"name": f.name, "role": f.role, "sha256": f.sha256, "size": f.size}
                    for f in self.files
                ],
            },
            sort_keys=True,
        ).encode("utf-8")

    @classmethod
    def parse(cls, body: bytes) -> Manifest:
        try:
            raw = json.loads(body)
            manifest = cls(
                datetime.fromisoformat(raw["cutoff"]).astimezone(UTC),
                datetime.fromisoformat(raw["deadline"]).astimezone(UTC),
                datetime.fromisoformat(raw["sealedAt"]).astimezone(UTC),
                tuple(Entry(f["name"], f["role"], f["sha256"], f["size"]) for f in raw["files"]),
            )
            named = all(_NAME.fullmatch(f.name) and f.role in ROLES for f in manifest.files)
            if manifest.body() != body or not named:
                raise ValueError("not as written")
        except (ValueError, KeyError, TypeError) as exc:
            raise EvidenceError("not a seal manifest") from exc
        return manifest

    def folder(self) -> str:
        """Where this seal's copies are kept, relative to the evidence folder."""
        return f"{SEAL_DIR}/{hashlib.sha256(self.body()).hexdigest()}"


@dataclass(frozen=True)
class Sealed:
    manifest: Manifest
    record: Record
    anchors: list[str]
    stamped: bool
    """A signature-checked stamp dated by the deadline covers the seal."""

    def block(self) -> str:
        """What to commit: digests only, no forecast rows."""
        lines = [
            f"seal for cutoff {self.manifest.cutoff.isoformat()}",
            f"deadline {self.manifest.deadline.isoformat()}",
            f"sealed at {self.manifest.sealed_at.isoformat()}",
            f"log {self.record.seq}:{self.record.hash}",
        ]
        lines += [
            f"{f.role} {f.name} sha256:{f.sha256} bytes:{f.size}" for f in self.manifest.files
        ]
        return "\n".join(lines)


def _check_names(given: Sequence[str], required: Sequence[str], support: Sequence[str]) -> None:
    bad = [n for n in [*given, *required, *support] if not _NAME.fullmatch(n)]
    if bad:
        raise SealRefusedError(f"not a name (a-z, 0-9 and -): {bad[0]!r}")
    both = sorted(set(given) & set(support))
    if both:
        raise SealRefusedError(f"both an arm and a support file: {', '.join(both)}")
    if not required:
        raise SealRefusedError("name the arms the test needs")
    missing = sorted(set(required) - set(given))
    if missing:
        raise SealRefusedError(f"missing arm(s): {', '.join(missing)}")
    extra = sorted(set(given) - set(required))
    if extra:
        raise SealRefusedError(f"unexpected arm(s): {', '.join(extra)}")


def _read_file(name: str, path: Path) -> bytes:
    try:
        with path.open("rb") as handle:
            body = handle.read(MAX_ARM_BYTES + 1)
    except OSError as exc:
        raise SealRefusedError(f"{name}: cannot read {path}: {exc}") from exc
    if not body:
        raise SealRefusedError(f"{name}: {path} is empty")
    if len(body) > MAX_ARM_BYTES:
        raise SealRefusedError(f"{name}: {path} is too large")
    return body


def _write(target: Path, body: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        handle.write(body)
        handle.flush()
        os.fsync(handle.fileno())


def _check_times(cutoff: datetime, deadline: datetime, now: datetime) -> None:
    if deadline < cutoff:
        raise SealRefusedError("the deadline is before the cutoff")
    if now < cutoff:
        raise SealRefusedError(
            f"the cutoff ({cutoff.isoformat()}) has not passed: it is {now.isoformat()}"
        )
    if now > deadline:
        raise SealRefusedError(
            f"the deadline ({deadline.isoformat()}) has passed: it is {now.isoformat()}"
        )


def _refuse_second(store: EvidenceStore, cutoff: datetime) -> None:
    for record in store.records():
        if record.source == SOURCE and Manifest.parse(store.load(record)).cutoff == cutoff:
            raise SealRefusedError(
                f"the cutoff {cutoff.isoformat()} is already sealed (seq {record.seq})"
            )


def seal(
    store: EvidenceStore,
    arms: Mapping[str, Path],
    required: Sequence[str],
    cutoff: datetime,
    deadline: datetime,
    clock: Callable[[], datetime],
    *,
    support: Mapping[str, Path] | None = None,
    authorities: Sequence[Authority] = (),
    fetcher: Fetcher | None = None,
    http: httpx.Client | None = None,
) -> Sealed:
    """Seal ``arms`` (name -> output file) and ``support`` files for ``cutoff`` and stamp
    the log's head.

    Raises :class:`SealRefusedError`, writing nothing, when an arm is missing or
    unexpected, a file unreadable or empty, the clock is outside cutoff..deadline, or the
    cutoff is already sealed."""
    if cutoff.tzinfo is None or deadline.tzinfo is None:
        raise SealRefusedError("the cutoff and the deadline need a time zone")
    cutoff, deadline = cutoff.astimezone(UTC), deadline.astimezone(UTC)
    support = support or {}
    _check_names(list(arms), required, list(support))
    paths = {**{n: ("arm", p) for n, p in arms.items()}}
    paths.update({n: ("support", p) for n, p in support.items()})
    # all held at once (each up to MAX_ARM_BYTES), so what is hashed is what is copied
    bodies = {name: _read_file(name, paths[name][1]) for name in sorted(paths)}
    entries = tuple(
        Entry(n, paths[n][0], hashlib.sha256(b).hexdigest(), len(b)) for n, b in bodies.items()
    )
    with store.locked():
        now = clock().astimezone(UTC)
        _check_times(cutoff, deadline, now)
        _refuse_second(store, cutoff)
        manifest = Manifest(cutoff, deadline, now, entries)
        for name, body in bodies.items():
            _write(store.root / manifest.folder() / name, body)
        record = store.append(SOURCE, f"seal:{cutoff.isoformat()}", manifest.body(), now)
    try:
        # a run with no sources: today's checkpoint and the stamps, which cover the manifest
        run = collect(store, fetcher or Fetcher(), (), (), clock, authorities, http)
        stamped = _stamped_by(store, record, deadline, _roots(store, authorities))
    except (EvidenceError, SnapshotError, OSError) as exc:
        raise EvidenceError(
            f"the seal IS in the log (seq {record.seq}: do not seal again), but stamping it "
            f"failed: {exc}. Run `ontheclock news collect` on this folder before the deadline"
        ) from exc
    return Sealed(manifest, record, run.anchors, stamped)


def _roots(
    store: EvidenceStore, authorities: Sequence[Authority]
) -> dict[str, Sequence[x509.Certificate]]:
    out: dict[str, Sequence[x509.Certificate]] = {}
    for authority in authorities:
        try:
            roots = pinned_roots(authority, store.root / ROOTS)
        except AnchorError:
            continue  # ``EvidenceStore.verify`` reports a bad root file
        if roots is not None:
            out[authority.name] = roots
    return out


def _good_stamp(
    store: EvidenceStore, anchor: Anchor, roots: Sequence[x509.Certificate]
) -> datetime | None:
    """The time in the signed answer, if its signature is good and it covers that head."""
    path = store.root / ANCHOR_DIR / f"{anchor.seq}-{anchor.authority}.tsr"
    try:
        answer = path.read_bytes()
        stamp = check_answer(answer, imprint_of(anchor.seq, anchor.head))
        check_signature(answer, roots, stamp.gen_time)
    except (OSError, AnchorError):
        return None
    return stamp.gen_time


def _stamped_by(
    store: EvidenceStore,
    record: Record,
    deadline: datetime,
    trust: Mapping[str, Sequence[x509.Certificate]],
) -> bool:
    """Whether a signature-checked stamp dated by the deadline covers ``record``: the
    stamp of its own line or of any later one (the chain ties them)."""
    records = store.records()
    for anchor in store.anchors()[0]:
        roots = trust.get(anchor.authority)
        if roots is None or not record.seq <= anchor.seq <= len(records):
            continue
        if records[anchor.seq - 1].hash != anchor.head:
            continue
        when = _good_stamp(store, anchor, roots)
        if when is not None and when <= deadline:
            return True
    return False


def _check_copies(store: EvidenceStore, manifest: Manifest) -> list[str]:
    folder = store.root / manifest.folder()
    problems: list[str] = []
    for entry in manifest.files:
        try:
            body = _read_file(entry.name, folder / entry.name)
        except SealRefusedError as exc:
            problems.append(str(exc))
            continue
        if len(body) != entry.size or hashlib.sha256(body).hexdigest() != entry.sha256:
            problems.append(f"{entry.name}: the file was changed after it was sealed")
    names = {f.name for f in manifest.files}
    if folder.is_dir():
        problems += [
            f"{p.name}: a file the seal does not name"
            for p in sorted(folder.iterdir())
            if p.name not in names
        ]
    return problems


@dataclass(frozen=True)
class Verdict:
    problems: list[str]
    unproven: list[str]
    """Why nothing is proven: no outside proof of time, or no protocol to compare with."""
    notes: list[str]


UNCHECKED = "the cutoffs and deadlines were not checked against the protocol: give each pair"


def verify_seals(
    store: EvidenceStore,
    *,
    required: Sequence[str] = (),
    protocol: Mapping[datetime, datetime] | None = None,
    expect: tuple[int, str] | None = None,
    authorities: Sequence[Authority] = (),
    now: datetime | None = None,
) -> Verdict:
    """Check the log, then every seal. ``protocol`` maps each of the protocol's cutoffs
    to its deadline: each seal must carry one of those pairs, and each cutoff must be
    sealed once. ``required`` arms must all be in each; ``expect`` is the ``log SEQ:HASH`` line
    of a committed block."""
    trust = _roots(store, authorities)
    base = store.verify(expect=expect, trust=trust or None, now=now)
    problems, notes = list(base.problems), list(base.notes)
    protocol = protocol or {}
    unproven = [] if protocol else [UNCHECKED]
    try:
        records = [r for r in store.records() if r.source == SOURCE]
    except (EvidenceError, OSError):
        return Verdict(problems, unproven, notes)  # already reported above
    seen: dict[datetime, int] = {}
    for record in records:
        try:
            manifest = Manifest.parse(store.load(record))
        except EvidenceError as exc:
            problems.append(f"seal at seq {record.seq}: {exc}")
            continue
        name = f"seal at seq {record.seq}"
        found = _check_seal(store, record, manifest, required)
        found += _check_protocol(manifest, protocol)
        if manifest.cutoff in seen:
            found.append(f"its cutoff was already sealed at seq {seen[manifest.cutoff]}")
        seen.setdefault(manifest.cutoff, record.seq)
        problems += [f"{name}: {p}" for p in found]
        deadline = protocol.get(manifest.cutoff, manifest.deadline)
        if not _proven(store, record, deadline, trust):
            unproven.append(f"{name}: no signature-checked timestamp by its deadline")
    problems += [
        f"the cutoff {c.isoformat()} is not sealed" for c in sorted(set(protocol) - set(seen))
    ]
    if not records:
        problems.append("no seal found")
    return Verdict(problems, unproven, notes)


def _check_protocol(manifest: Manifest, protocol: Mapping[datetime, datetime]) -> list[str]:
    if not protocol:
        return []
    deadline = protocol.get(manifest.cutoff)
    if deadline is None:
        return [f"its cutoff {manifest.cutoff.isoformat()} is not one of the protocol's"]
    if manifest.deadline != deadline:
        return [f"its deadline {manifest.deadline.isoformat()} is not the protocol's"]
    return []


def _proven(
    store: EvidenceStore,
    record: Record,
    deadline: datetime,
    trust: Mapping[str, Sequence[x509.Certificate]],
) -> bool:
    try:
        return _stamped_by(store, record, deadline, trust)
    except (EvidenceError, OSError):
        return False


def _check_seal(
    store: EvidenceStore, record: Record, manifest: Manifest, required: Sequence[str]
) -> list[str]:
    problems: list[str] = []
    if record.fetched_at != manifest.sealed_at:
        problems.append("its time is not the time on its log line")
    if not manifest.cutoff <= record.fetched_at <= manifest.deadline:
        problems.append("it was not made between its cutoff and its deadline")
    missing = sorted(set(required) - {a.name for a in manifest.arms})
    if missing:
        problems.append(f"missing arm(s): {', '.join(missing)}")
    return problems + _check_copies(store, manifest)
