"""People who asked not to be profiled.

The assistant looks at how a draft's managers drafted before (their league's earlier
seasons, and on Sleeper their other leagues) to guess their style. Anyone can ask to be
left out. Their account then goes on the exclusion list, and from then on:

* their other drafts are never looked up;
* past drafts that are read anyway (their league's history) are not used for them;
* they start every draft like a manager nobody has seen before.

Nothing about a person is stored to build these profiles (they are worked out in memory
for one prediction and dropped), so there is nothing else to delete.

The list itself must not become a register of people. It holds only a keyed hash of each
account id (HMAC-SHA256 with a secret salt, the same scheme as the training corpus but a
**different salt**, so an entry can't be matched against the corpus or against Sleeper
without the salt). The file is one hash per line; lines starting with ``#`` are comments.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path

from ontheclock.prediction.corpus import UserHasher

SALT_ENV = "ONTHECLOCK_PROFILE_SALT"
DEFAULT_DIR = Path.home() / ".ontheclock"
DEFAULT_EXCLUSIONS_FILE = DEFAULT_DIR / "profile_exclusions"
DEFAULT_SALT_FILE = DEFAULT_DIR / "profile_salt"

_HASH = re.compile(r"[0-9a-f]{16}")


class ExclusionList:
    def __init__(self, hashes: Iterable[str] = (), *, salt_file: Path | None = None) -> None:
        """``salt_file`` defaults to :data:`DEFAULT_SALT_FILE`. The salt is only read
        (and, the first time, created) once it is needed: an empty list recognises
        nobody without it, so merely checking the list leaves no file behind."""
        self._hashes = set(hashes)
        self._salt_file = salt_file
        self._hasher: UserHasher | None = None

    def __len__(self) -> int:
        return len(self._hashes)

    def _hash(self, account: str | None) -> str | None:
        if self._hasher is None:
            self._hasher = UserHasher.from_file(self._salt_file or DEFAULT_SALT_FILE, env=SALT_ENV)
        return self._hasher(account)

    def excludes(self, account: str | None) -> bool:
        """True if this platform account id is on the list. An unknown account
        (``None`` or blank) is not."""
        if not self._hashes or not account:
            return False
        return self._hash(account) in self._hashes

    def excluded(self, accounts: Iterable[str | None]) -> frozenset[str]:
        """The accounts among ``accounts`` that are on the list."""
        return frozenset(a for a in accounts if a and self.excludes(a))

    def add(self, account: str) -> bool:
        """Put an account on the list. Returns False if it was already there."""
        hashed = self._hash(account)
        if hashed is None:
            raise ValueError("an account id is needed")
        if hashed in self._hashes:
            return False
        self._hashes.add(hashed)
        return True

    def remove(self, account: str) -> bool:
        """Take an account off the list (it was added by mistake, or the person changed
        their mind). Returns False if it was not there."""
        hashed = self._hash(account) if self._hashes else None
        if hashed is None or hashed not in self._hashes:
            return False
        self._hashes.discard(hashed)
        return True

    # ------------------------------------------------------------------ storage

    @classmethod
    def load(cls, path: Path | None = None, *, salt_file: Path | None = None) -> ExclusionList:
        """The list in ``path`` (default :data:`DEFAULT_EXCLUSIONS_FILE`; empty if the
        file doesn't exist yet). The salt comes from ``ONTHECLOCK_PROFILE_SALT`` (hex)
        or ``salt_file``.

        A list that exists but can't be read raises ``OSError``/``ValueError``: the
        caller must then not build profiles at all, because it can't tell who asked to
        be left out. Entries without their salt can't be right either (a new salt would
        be made and every entry would silently stop matching), so that raises too.
        """
        path = path or DEFAULT_EXCLUSIONS_FILE
        salt_file = salt_file or DEFAULT_SALT_FILE
        entries: list[str] = []
        if path.exists():
            for line_no, line in enumerate(path.read_text().splitlines(), start=1):
                text = line.strip()
                if not text or text.startswith("#"):
                    continue
                if not _HASH.fullmatch(text):
                    raise ValueError(f"{path}: line {line_no} is not an exclusion entry")
                entries.append(text)
        if entries and not (os.environ.get(SALT_ENV) or salt_file.exists()):
            raise ValueError(
                f"{path} has entries but their salt is missing ({salt_file} or {SALT_ENV}); "
                "without it nobody on the list can be recognised"
            )
        return cls(entries, salt_file=salt_file)

    def save(self, path: Path | None = None) -> None:
        """Write the list (mode 600), replacing the file in one step so a crash can't
        leave half a list."""
        path = path or DEFAULT_EXCLUSIONS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write("# Accounts that asked not to be profiled (keyed hashes; see privacy.py)\n")
            fh.writelines(f"{entry}\n" for entry in sorted(self._hashes))
        os.replace(temporary, path)
