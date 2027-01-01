"""Replacing the models a running server uses, without a deploy (docs/DEPLOY.md, "New
models without a deploy").

The models folder a deployed server reads is on its volume (``/data/bundle/models``,
kept there by the image's entrypoint). An upload is a zip of a folder that
``ontheclock predict train --out`` wrote. It is unpacked next to the live folder, loaded
the same way predictions load it, and only then swapped in; the folder it replaces is
kept as ``models.prev`` for one rollback. Nothing in the upload is trusted: only plain
files with plain names, a bounded number and size, and nothing outside the new folder.

Everything here is synchronous and runs on a worker thread; :class:`ModelSwapper`
serialises uploads and rollbacks with a lock.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from ontheclock.sessions.predictions import ModelStore

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 64 * 1024 * 1024
"""The zip as sent (a real models folder zips to about 1 MB)."""
MAX_FILES = 32
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
"""Unpacked, counted as the bytes are written, not as the zip claims."""
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.(json|txt)$")
REQUIRED = ("archetypes.json", "adp.json")
"""What :class:`ModelStore` reads (its default model and the ADP tables)."""
MANIFEST = "MANIFEST"
PROOF_FILE = "replay-proof.json"
"""A large run's results, kept beside a folder's model files (:mod:`ontheclock.model_proof`):
never sent, and no part of the folder's digest."""
_CHUNK = 1024 * 1024


class UploadRejectedError(ValueError):
    """The upload is not a models folder this server can use. The message is safe to
    send back: it names no path on the server."""


@dataclass(frozen=True, slots=True)
class ModelsInfo:
    """What a models folder holds, for the operator."""

    files: dict[str, str]
    """File name to its SHA-256."""
    digest: str
    """One SHA-256 over the names and contents, to compare with a folder on the PC."""
    previous: bool
    """Whether a folder to roll back to is kept."""

    def as_dict(self) -> dict[str, object]:
        return {"files": self.files, "digest": self.digest, "previous": self.previous}


def model_files(folder: Path) -> list[Path]:
    """The files of ``folder`` an upload carries: plain .json/.txt files at its top
    level (on the server's side, everything the folder holds)."""
    return [
        path
        for path in sorted(folder.iterdir())
        if path.is_file()
        and not path.is_symlink()
        and FILE_NAME.fullmatch(path.name)
        and path.name != PROOF_FILE
    ]


def folder_digest(folder: Path) -> tuple[dict[str, str], str]:
    """Each model file's SHA-256 and one over all of them (names sorted), the same on
    the PC and the server, so the CLI can tell whether the server already has a folder."""
    files: dict[str, str] = {}
    overall = hashlib.sha256()
    for path in model_files(folder):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        files[path.name] = digest
        overall.update(f"{path.name}\0{digest}\n".encode())
    return files, overall.hexdigest()


def unpack(archive: IO[bytes], into: Path) -> list[str]:
    """Unpacks a models zip into the empty folder ``into``: plain files at the top level
    only, with plain names, within the limits. Raises :class:`UploadRejectedError`."""
    try:
        bundle = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise UploadRejectedError("the upload is not a zip file") from exc
    names: list[str] = []
    total = 0
    with bundle:
        entries = bundle.infolist()
        if len(entries) > MAX_FILES:
            raise UploadRejectedError(f"more than {MAX_FILES} files")
        seen = [entry.filename for entry in entries]
        if len(set(seen)) != len(seen):
            raise UploadRejectedError("a file name appears twice")
        for entry in entries:
            name = entry.filename
            if entry.is_dir() or not FILE_NAME.fullmatch(name):
                raise UploadRejectedError(
                    f"{name[:90]!r} is not a plain .json or .txt file at the top level"
                )
            total = _copy_entry(bundle, entry, into / name, total)
            names.append(name)
    missing = [name for name in REQUIRED if name not in names]
    if missing:
        raise UploadRejectedError(f"no {', '.join(missing)} in the upload")
    return names


def _copy_entry(bundle: zipfile.ZipFile, entry: zipfile.ZipInfo, target: Path, total: int) -> int:
    """Writes one entry, counting the bytes really written against both limits (a zip
    can claim any size). Returns the new running total."""
    written = 0
    try:
        with bundle.open(entry) as source, target.open("xb") as sink:
            while chunk := source.read(_CHUNK):
                written += len(chunk)
                if written > MAX_FILE_BYTES or total + written > MAX_TOTAL_BYTES:
                    raise UploadRejectedError("the files are larger than this server takes")
                sink.write(chunk)
    except (zipfile.BadZipFile, OSError, EOFError, RuntimeError) as exc:
        # RuntimeError: an encrypted entry. NotImplementedError is a RuntimeError too.
        raise UploadRejectedError(f"{entry.filename!r} could not be read") from exc
    return total + written


def check_loads(folder: Path) -> None:
    """Loads ``folder`` the way the predictions will. Raises
    :class:`UploadRejectedError` if it can't be (whatever the files make it raise)."""
    try:
        ModelStore(folder).loaded()
    except Exception as exc:  # a boundary: any failure means the folder is not usable
        raise UploadRejectedError(
            f"the models do not load on this server ({type(exc).__name__})"
        ) from exc


class ModelSwapper:
    """Swaps the live models folder for an uploaded one, or back. ``live`` is the folder
    the server's :class:`ModelStore` reads; its parent is the kept bundle on the volume."""

    def __init__(self, live: Path, store: ModelStore) -> None:
        self.live = live
        self.store = store
        self._lock = threading.Lock()
        self._recover()

    @property
    def _spare(self) -> Path:
        return self.live.with_name(self.live.name + ".swap")

    def _recover(self) -> None:
        """Finishes or undoes a swap that a stop cut short, before anything is served.
        Uploads and rollbacks rename folders one at a time, so a stop between two renames
        can leave no live folder (or no folder to roll back to) though both copies exist."""
        try:
            if not self.live.exists():
                if self._spare.is_dir():  # mid-rollback: the target is ready, finish it
                    self._spare.rename(self.live)
                elif self._prev.is_dir():  # mid-upload: go back to what was live
                    self._prev.rename(self.live)
                else:
                    return
                log.warning("models: put back %s after an interrupted swap", self.live)
            elif self._spare.is_dir() and not self._prev.exists():
                self._spare.rename(self._prev)  # a rollback stopped before its first swap
                log.warning("models: put back %s after an interrupted rollback", self._prev)
            else:
                return  # nothing was cut short: keep what the start already read
            self.store.reset()
        except OSError as exc:
            log.warning("models: could not repair an interrupted swap (%s)", exc)

    @property
    def _new(self) -> Path:
        return self.live.with_name(self.live.name + ".new")

    @property
    def _prev(self) -> Path:
        return self.live.with_name(self.live.name + ".prev")

    def info(self) -> ModelsInfo | None:
        """The live folder's files (``None``: there is none)."""
        if not self.live.is_dir():
            return None
        files, digest = folder_digest(self.live)
        return ModelsInfo(files, digest, self._prev.is_dir())

    def upload(self, archive: IO[bytes]) -> ModelsInfo:
        """Unpacks, checks and swaps in a models zip; the replaced folder becomes the one
        to roll back to. On any failure the live folder is untouched."""
        with self._lock:
            shutil.rmtree(self._new, ignore_errors=True)
            self._new.mkdir(parents=True)
            try:
                unpack(archive, self._new)
                check_loads(self._new)
            except BaseException:
                shutil.rmtree(self._new, ignore_errors=True)
                raise
            self._swap_in(self._new)
            return self._after_swap()

    def rollback(self) -> ModelsInfo:
        """Puts the folder an upload replaced back (the current one becomes the one to
        roll back to, so a rollback can be undone the same way)."""
        with self._lock:
            if not self._prev.is_dir():
                raise UploadRejectedError("there is no earlier models folder to go back to")
            check_loads(self._prev)
            spare = self._spare
            shutil.rmtree(spare, ignore_errors=True)
            self._prev.rename(spare)
            self._swap_in(spare)
            return self._after_swap()

    def _swap_in(self, ready: Path) -> None:
        """Two renames on one volume: the live folder becomes ``.prev``, ``ready`` the
        live one. A crash between them leaves no live folder but both copies on disk."""
        if self.live.is_dir():
            shutil.rmtree(self._prev, ignore_errors=True)
            self.live.rename(self._prev)
        ready.rename(self.live)
        _note_models_in_manifest(self.live.parent / MANIFEST)

    def _after_swap(self) -> ModelsInfo:
        self.store.reset()
        check_loads_store(self.store)
        info = self.info()
        assert info is not None  # noqa: S101 - just swapped in
        return info


def check_loads_store(store: ModelStore) -> None:
    """Loads the swapped-in folder into the live store now, so the next prediction
    doesn't pay for it (it was checked to load just before)."""
    try:
        store.loaded()
    except Exception as exc:  # checked a moment ago; a failure now is a disk problem
        raise UploadRejectedError(
            f"the new models could not be loaded ({type(exc).__name__})"
        ) from exc


def _note_models_in_manifest(path: Path) -> None:
    """The kept bundle must say it holds models, or a deploy that brings none would not
    use it (the entrypoint looks for the MANIFEST)."""
    lines = path.read_text().split() if path.is_file() else []
    if "models" not in lines:
        path.write_text("".join(f"{line}\n" for line in [*lines, "models"]))
