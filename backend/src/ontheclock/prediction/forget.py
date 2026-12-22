"""Taking a person or a league out of the training corpus, on request (security review H2).

The crawl keeps public Sleeper drafts with every account and league id replaced by a
keyed hash under the corpus salt (:class:`~ontheclock.prediction.corpus.UserHasher`).
Someone who asks to be removed is found the same way: their account id, hashed with that
salt, is the manager hash in every draft they were in (a league's id likewise).

Forgetting does three things:

1. the hash goes on the **forgotten list** (``~/.ontheclock/corpus_forgotten``, mode
   600), which the crawl reads, so later crawls never keep a draft they were in;
2. :func:`forget_corpus` writes a **new** copy of a corpus without those drafts (the
   source is never changed: deleting it afterwards is the operator's step, once the copy
   is checked);
3. models trained on the old corpus are retrained from the new one. They hold no one's
   drafts, only averages (ADP, style clusters), but the retrain is what makes the
   removal complete.

Like the profile exclusion list (:mod:`ontheclock.privacy`), the list holds only keyed
hashes, never ids, with a check value for its salt, so a list read under another salt
is refused instead of silently forgetting nobody.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from ontheclock.inseason.seasons import (
    SEASON_SHARD_PREFIX,
    SeasonWriter,
    read_seasons,
    season_hashes,
)
from ontheclock.prediction.corpus import (
    CorpusDraft,
    CorpusWriter,
    UserHasher,
    read_drafts,
    shard_files,
)

DEFAULT_FORGOTTEN_FILE = Path.home() / ".ontheclock" / "corpus_forgotten"
_HASH = re.compile(r"[0-9a-f]{16}")
_SALT_CHECK = re.compile(r"#\s*salt-check:\s*(\S*)")
_SALT_CHECK_PHRASE = "ontheclock corpus forgotten list"


class ForgottenList:
    """Hashes (corpus salt) of accounts and leagues that are never kept in the corpus."""

    def __init__(self, hasher: UserHasher, hashes: Iterable[str] = ()) -> None:
        self._hasher = hasher
        self._hashes = set(hashes)

    def __len__(self) -> int:
        return len(self._hashes)

    @property
    def hashes(self) -> frozenset[str]:
        return frozenset(self._hashes)

    def hash_of(self, raw_id: str) -> str:
        hashed = self._hasher(raw_id)
        if hashed is None:
            raise ValueError("an account or league id is needed")
        return hashed

    def add(self, raw_id: str) -> bool:
        """Forget an account or league id. False if it was already forgotten."""
        hashed = self.hash_of(raw_id)
        if hashed in self._hashes:
            return False
        self._hashes.add(hashed)
        return True

    def drops(self, draft: CorpusDraft) -> bool:
        """Whether ``draft`` involves anyone or any league on the list."""
        if not self._hashes:
            return False
        if draft.league_hash is not None and draft.league_hash in self._hashes:
            return True
        return any(m is not None and m in self._hashes for m in draft.team_managers.values())

    def _salt_check(self) -> str:
        return self._hasher(_SALT_CHECK_PHRASE) or ""

    @classmethod
    def load(cls, path: Path, hasher: UserHasher) -> ForgottenList:
        """The list in ``path`` (empty if the file doesn't exist). Raises ``ValueError``
        for a damaged list or one written under another salt."""
        entries: list[str] = []
        checks: list[str] = []
        if path.exists():
            for line_no, line in enumerate(path.read_text().splitlines(), start=1):
                text = line.strip()
                if found := _SALT_CHECK.fullmatch(text):
                    checks.append(found.group(1))
                    continue
                if not text or text.startswith("#"):
                    continue
                if not _HASH.fullmatch(text):
                    raise ValueError(f"{path}: line {line_no} is not a forgotten-list entry")
                entries.append(text)
        loaded = cls(hasher, entries)
        if entries and any(check != loaded._salt_check() for check in checks):
            raise ValueError(
                f"{path} was written with a different corpus salt than the one in use now; "
                "with this salt nobody on it would be recognised"
            )
        return loaded

    def save(self, path: Path) -> None:
        """Write the list (mode 600) in one step, so a crash can't leave half a list."""
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write("# Accounts and leagues taken out of the training corpus (keyed hashes)\n")
            if self._hashes:
                fh.write(f"# salt-check: {self._salt_check()}\n")
            fh.writelines(f"{entry}\n" for entry in sorted(self._hashes))
        os.replace(temporary, path)


@dataclass(frozen=True, slots=True)
class ForgetResult:
    kept: int
    dropped: int
    shards: int
    unit: str = "draft"
    """What was counted: ``draft``, or ``season`` for a league-season collection."""


def forget_corpus(source: Path, out: Path, forgotten: ForgottenList) -> ForgetResult:
    """Copy the corpus at ``source`` to the new directory ``out``, without the drafts
    ``forgotten`` drops. One shard is written per source shard, under the same name.
    ``out`` must not exist yet; ``source`` is only read."""
    if out.exists():
        raise ValueError(f"{out} already exists: the copy goes to a new directory")
    shards = shard_files(source)
    if not shards:
        raise ValueError(f"{source} holds no corpus shards")
    seasons = [shard.name.startswith(SEASON_SHARD_PREFIX) for shard in shards]
    if all(seasons):
        return _forget_seasons(shards, out, forgotten)
    if any(seasons):
        raise ValueError(f"{source} mixes draft and season shards: copy each kind on its own")
    out.mkdir(parents=True)
    kept = dropped = 0
    for shard in shards:
        with CorpusWriter(out / shard.name) as writer:
            for draft in read_drafts(shard, skip_invalid=False):
                if forgotten.drops(draft):
                    dropped += 1
                else:
                    writer.write(draft)
                    kept += 1
    return ForgetResult(kept=kept, dropped=dropped, shards=len(shards))


def _forget_seasons(shards: list[Path], out: Path, forgotten: ForgottenList) -> ForgetResult:
    """The same for a collection of league seasons (``sleeper seasons``): a season is
    left out when its league, or any manager in it, is on the list."""
    hashes = forgotten.hashes
    out.mkdir(parents=True)
    kept = dropped = 0
    for shard in shards:
        with SeasonWriter(out / shard.name) as writer:
            for season in read_seasons(shard, skip_invalid=False, open_seal=True):
                if hashes & season_hashes(season):
                    dropped += 1
                else:
                    writer.write(season)
                    kept += 1
    return ForgetResult(kept=kept, dropped=dropped, shards=len(shards), unit="season")
