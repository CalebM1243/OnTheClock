"""People who asked not to be profiled.

The assistant looks at how a draft's managers drafted before (their league's earlier
seasons, and on Sleeper their other leagues) to guess their style. Anyone can ask to be
left out. Their account then goes on the exclusion list, and from then on:

* their other drafts are never looked up;
* past drafts that are read anyway (their league's history) are not used for them;
* they start every draft like a manager nobody has seen before.

Nothing about a person is stored to build these profiles (they are worked out in memory
for one prediction and dropped), so for profiles there is nothing to delete.

**What the list does not cover: the training corpus.** The crawl that the models are
trained on may hold drafts this person took part in, with every account id replaced by
a hash under the corpus's own salt. Being on this list does not remove those drafts, and
it can't: the two salts are different on purpose, so an entry here can't be matched to a
corpus row. Taking someone out of the corpus is a separate step (hash their id with the
corpus salt, drop the drafts they are in, retrain) that nothing does yet. Don't tell
anyone that opting out removes them from "everything".

The list itself must not become a register of people. It holds only a keyed hash of each
account id (HMAC-SHA256 with a secret salt, the same scheme as the training corpus but a
**different salt**, so an entry can't be matched against the corpus or against Sleeper
without the salt). The file is one hash per line; lines starting with ``#`` are comments.

A list only works with the salt it was written with: under any other salt every entry
silently stops matching, and people who opted out would be profiled again. So the file
also carries a check value for its salt (the keyed hash of a fixed phrase, which gives
nothing away about the salt or the entries), and a list whose check value doesn't match
the salt in use is refused instead of being read as "nobody is excluded".
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from ontheclock.prediction.corpus import UserHasher

log = logging.getLogger(__name__)

CHECK_SECONDS = 60.0
SALT_ENV = "ONTHECLOCK_PROFILE_SALT"
DEFAULT_DIR = Path.home() / ".ontheclock"
DEFAULT_EXCLUSIONS_FILE = DEFAULT_DIR / "profile_exclusions"
DEFAULT_SALT_FILE = DEFAULT_DIR / "profile_salt"

_HASH = re.compile(r"[0-9a-f]{16}")
_SALT_CHECK = re.compile(r"#\s*salt-check:\s*(\S*)")
_SALT_CHECK_PHRASE = "ontheclock profile exclusion list"


class OptedOut:
    """Whether an account asked not to be profiled, for the reader of a platform whose
    account ids are gone by the time a profile is made (Yahoo). The list is read again
    after :data:`CHECK_SECONDS`. While it can't be read everyone counts as having asked."""

    def __init__(
        self,
        exclusions_file: Path | None,
        salt_file: Path | None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._files = (exclusions_file, salt_file)
        self._monotonic = monotonic
        self._list: ExclusionList | None = None
        self._read_at = float("-inf")

    def __call__(self, account: str) -> bool:
        if self._monotonic() - self._read_at >= CHECK_SECONDS:
            self._read_at = self._monotonic()
            path, salt_file = self._files
            try:
                # Without a file set no profile is made on this server at all.
                self._list = None if path is None else ExclusionList.load(path, salt_file=salt_file)
            except (OSError, ValueError) as exc:
                log.warning("the exclusion list can't be read (%s)", type(exc).__name__)
                self._list = None
        try:
            return self._list is None or self._list.excludes(account)
        except (OSError, ValueError):
            return True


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

    def salt_check(self) -> str:
        """What a file written with the salt in use carries on its ``salt-check`` line."""
        return self._hash(_SALT_CHECK_PHRASE) or ""

    def excludes(self, account: str | None) -> bool:
        """True if this platform account id is on the list. An unknown account
        (``None`` or blank) is not."""
        if not self._hashes or not account:
            return False
        return self._hash(account) in self._hashes

    def excluded(self, accounts: Iterable[str | None]) -> frozenset[str]:
        """The accounts among ``accounts`` that are on the list."""
        return frozenset(a for a in accounts if a and self.excludes(a))

    def mark(self, account: str | None) -> str | None:
        """What to keep of an account whose id is not kept, so that a later request not to
        be profiled still finds it: its keyed hash, after the salt's check value. ``None``
        for no account, or while there is no salt (it is not made for this)."""
        file = self._salt_file or DEFAULT_SALT_FILE
        if not account or not (os.environ.get(SALT_ENV) or file.exists()):
            return None
        return f"{self.salt_check()}{self._hash(account)}"

    def excludes_mark(self, mark: str | None) -> bool:
        """Whether the account behind ``mark`` is on the list. One that can't be told (no
        mark, or another salt's) counts as on it, unless the list is empty."""
        if not self._hashes:
            return False
        check = self.salt_check()
        return mark is None or mark[: len(check)] != check or mark[len(check) :] in self._hashes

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
        be made and every entry would silently stop matching), so that raises too. So
        does a list written with a different salt than the one in use now (say, the
        environment variable was set to something else): see the module docstring.

        A list from before the check value existed has no ``salt-check`` line. It is
        read as before, and gets the line the next time it is saved.
        """
        path = path or DEFAULT_EXCLUSIONS_FILE
        salt_file = salt_file or DEFAULT_SALT_FILE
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
                    raise ValueError(f"{path}: line {line_no} is not an exclusion entry")
                entries.append(text)
        if entries and not (os.environ.get(SALT_ENV) or salt_file.exists()):
            raise ValueError(
                f"{path} has entries but their salt is missing ({salt_file} or {SALT_ENV}); "
                "without it nobody on the list can be recognised"
            )
        loaded = cls(entries, salt_file=salt_file)
        # Only a list with entries is checked: an empty one excludes nobody under any
        # salt, and checking it would create a salt file just for looking.
        if entries and checks and any(check != loaded.salt_check() for check in checks):
            raise ValueError(
                f"{path} was written with a different salt than the one in use now "
                f"({SALT_ENV} if it is set, otherwise {salt_file}); with this salt nobody "
                "on the list would be recognised"
            )
        return loaded

    def save(self, path: Path | None = None) -> None:
        """Write the list (mode 600), replacing the file in one step so a crash can't
        leave half a list."""
        path = path or DEFAULT_EXCLUSIONS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write("# Accounts that asked not to be profiled (keyed hashes; see privacy.py)\n")
            if self._hashes:
                fh.write(f"# salt-check: {self.salt_check()}\n")
            fh.writelines(f"{entry}\n" for entry in sorted(self._hashes))
        os.replace(temporary, path)
