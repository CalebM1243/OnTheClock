"""What the server needs to rewind a season's drafts, kept on its volume
(``ONTHECLOCK_REWIND_DIR``, one folder per season):

* ``projections.json``: Sleeper's season projections. Saved the first time a rewind
  needs them and **never replaced**: the rewind must keep using the payload it checked.
* ``stats.json`` and ``weekly/<season>-wNN.json``: the season's real stats, as a whole
  and week by week. While the season is played, the totals and the last week played are
  read again after :data:`REFRESH_S`. Once it is over, all of them are read one more
  time and then kept; ``final.json`` marks that this was done.
* ``pack/``: what only the crawl corpus knows, uploaded by the operator
  (``ontheclock backtest rewind-pack``, then ``ontheclock admin rewind push``):
  ``adp-book.json``, the season's ADP tables week by week (each draft gets the one from
  before its own week), and optionally ``archetypes.json`` + ``report.json``, a pick
  model that held the season out.

Nothing is trusted on load: the projections must pass the same leak check as a backtest
(``ontheclock backtest adp-check --stats``), and a pick model whose report does not say
it held the season out is not used for odds (the rewind says so).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.adp_check import leak_check, payload_adp
from ontheclock.backtest.rewind import CLEAN_SEASONS, RewindRefusedError
from ontheclock.backtest.run import SeasonData
from ontheclock.backtest.scoring import points_by_player
from ontheclock.model_upload import FILE_NAME, UploadRejectedError, _copy_entry
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook, DatasetConfig
from ontheclock.prediction.models import load_model
from ontheclock.prediction.pipeline import Split, trained_max_rounds, trained_team_range

WEEKS = 17
"""Fantasy weeks scored, as in the backtests (docs/BACKTEST.md)."""
REFRESH_S = 24 * 3600.0
MAX_PAYLOAD_BYTES = 64 * 1024 * 1024
LEAK_GAP = 0.15
"""As ``backtest adp-check``: projections that rank a position's season this much
better than the ADP beside them, in two positions or more, know how it went."""
ADP_KEY = "adp_ppr"
FINAL = "final.json"
PACK = "pack"
BOOK = "adp-book.json"
MODEL_FILES = ("archetypes.json", "report.json")
PACK_FILES = frozenset({BOOK, *MODEL_FILES})
MAX_PACK_BYTES = 128 * 1024 * 1024
_SEASON = re.compile(r"^\d{4}$")


class SeasonNotReadyError(RuntimeError):
    """The server lacks something a rewind of the season needs. The message is for the
    person and names no path."""


def season_dir(root: Path, season: str) -> Path:
    if not _SEASON.fullmatch(season) or season not in CLEAN_SEASONS:
        raise ValueError(f"not a season rewinds cover: {season!r}")
    return root / season


def week_file(root: Path, season: str, week: int) -> Path:
    return season_dir(root, season) / "weekly" / f"{season}-w{week:02d}.json"


# ------------------------------------------------------------------- fetching

Fetch = Callable[[], Awaitable[Any]]


@dataclass(frozen=True)
class SeasonSource:
    """How the server reads a season's payloads (the Sleeper client's raw calls)."""

    projections: Callable[[str], Awaitable[Any]]
    stats: Callable[[str], Awaitable[Any]]
    week_stats: Callable[[str, int], Awaitable[Any]]


def _write(path: Path, payload: Any) -> None:
    """Writes ``payload`` as JSON next to ``path`` and moves it in place, so a reader
    never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, separators=(",", ":")).encode()
    if len(data) > MAX_PAYLOAD_BYTES:
        raise SeasonNotReadyError("Sleeper sent more data than expected; try again later.")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as out:
        out.write(data)
    os.replace(out.name, path)


def _fresh(path: Path, now: float) -> bool:
    return path.is_file() and now - path.stat().st_mtime < REFRESH_S


async def ensure_season(
    root: Path,
    season: str,
    source: SeasonSource,
    *,
    weeks_played: int,
    finished: bool,
    now: Callable[[], float] = time.time,
) -> None:
    """Saves what is missing (or stale) of ``season``'s payloads under ``root``.
    ``weeks_played``: regular-season weeks with final stats (up to :data:`WEEKS`);
    ``finished``: the season is over, so its stats are read once more and then kept."""
    folder = season_dir(root, season)
    projections = folder / "projections.json"
    if not projections.is_file():
        _write(projections, await source.projections(season))
    stats = folder / "stats.json"
    final = folder / FINAL
    # Files saved while the season ran miss its last games and later corrections.
    settle = finished and not final.is_file()
    if settle or not stats.is_file() or (not finished and not _fresh(stats, now())):
        _write(stats, await source.stats(season))
    last = min(weeks_played, WEEKS)
    for week in range(1, last + 1):
        path = week_file(root, season, week)
        # A week's stats can still be corrected in the days after it: the last week
        # played is read again until the season is over.
        if path.is_file() and not settle and (finished or week < last or _fresh(path, now())):
            continue
        _write(path, await source.week_stats(season, week))
    if settle:
        _write(final, {})  # only after every read worked: a failed one is tried again


# -------------------------------------------------------------------- loading


def _rows(path: Path) -> list[SleeperStatRow]:
    if path.stat().st_size > MAX_PAYLOAD_BYTES:
        raise SeasonNotReadyError("A saved season file is larger than expected.")
    return STAT_ROWS.validate_json(path.read_bytes())


def _week_rows(path: Path) -> list[SleeperStatRow]:
    """A week's rows as scoring reads them (:func:`~ontheclock.backtest.scoring.week_points`
    uses only the id and the stats): without the player's details, and without the
    rows it gives no points to (no ``pts_std`` and no game played). About a third of the
    memory of the rows as read, for the same points."""
    return [
        SleeperStatRow.model_construct(player_id=row.player_id, stats=row.stats)
        for row in _rows(path)
        if "pts_std" in row.stats or row.stats.get("gp", 0.0) > 0
    ]


def leaks(projections: Sequence[SleeperStatRow], stats: Sequence[SleeperStatRow]) -> bool:
    """Whether the projections rank the season clearly better than their own ADP in two
    positions or more: a sign they were revised during the season (docs/BACKTEST.md)."""
    if not payload_adp(projections, ADP_KEY):
        return True  # no ADP to compare with: nothing shows they are preseason
    actual = points_by_player(stats, ppr=1.0)
    checked = leak_check(projections, actual, adp_key=ADP_KEY)
    if len(checked) < 2:
        return True  # too little to compare: nothing shows they are preseason
    worse = sum(1 for one in checked if one.projections - one.adp > LEAK_GAP)
    return worse >= 2


def files_signature(folder: Path) -> tuple[tuple[str, int, int], ...]:
    """Names, sizes and times of a season's files: a loaded season is read again when
    this changes."""
    out = []
    for path in sorted(folder.rglob("*.json")):
        info = path.stat()
        out.append((str(path.relative_to(folder)), info.st_size, info.st_mtime_ns))
    return tuple(out)


def rewind_tables(tables: dict[str, Any], season: str) -> dict[str, Any]:
    """Of a pack's ADP tables, the ones a rewind can be given: the whole-season tables,
    and per format the latest week's table before each week of the season's rewind
    window (what :meth:`~ontheclock.prediction.dataset.AdpBook.lookup` returns for a
    draft of that week). The pack keeps every week; holding them all in memory took
    about 80 MB for 2025."""
    first, last = CLEAN_SEASONS[season]
    year = first.split("-W")[0]
    weeks = [f"{year}-W{n:02d}" for n in range(int(first[-2:]), int(last[-2:]) + 1)]
    dated: dict[str, list[str]] = {}
    keep = set()
    for key in tables:
        base, at, week = key.partition("@")
        if at:
            dated.setdefault(base, []).append(week)
        else:
            keep.add(key)
    for base, have in dated.items():
        for week in weeks:
            earlier = [one for one in have if one < week]
            if earlier:
                keep.add(f"{base}@{max(earlier)}")
    return {key: tables[key] for key in tables if key in keep}


def ready_seasons(root: Path | None) -> list[str]:
    """The seasons whose files are all in place for a rewind (the draft-position pack and
    the season's projections and stats), oldest first. Nothing is read or checked beyond
    that the files exist, so this is cheap; :func:`load_season` still does the leak check."""
    if root is None:
        return []
    ready = []
    for season in sorted(CLEAN_SEASONS):
        folder = season_dir(root, season)
        if all(
            path.is_file()
            for path in (folder / PACK / BOOK, folder / "projections.json", folder / "stats.json")
        ):
            ready.append(season)
    return ready


def load_season(root: Path, season: str) -> SeasonData:
    """The season's data for :func:`~ontheclock.backtest.rewind.rewind_seat`. Raises
    :class:`SeasonNotReadyError` when a file is missing and
    :class:`~ontheclock.backtest.rewind.RewindRefusedError` when the projections fail
    the leak check."""
    folder = season_dir(root, season)
    book_path = folder / PACK / BOOK
    if not book_path.is_file():
        raise SeasonNotReadyError(
            f"Rewinds of {season} drafts aren't set up on this server yet (no draft"
            " positions from that summer)."
        )
    try:
        projections = _rows(folder / "projections.json")
        stats = _rows(folder / "stats.json")
    except FileNotFoundError as exc:
        raise SeasonNotReadyError(f"The {season} season data hasn't been read yet.") from exc
    if leaks(projections, stats):
        raise RewindRefusedError(
            f"The {season} projections Sleeper gave us look like they were updated during"
            " the season, so a rewind would know how it went. Rewinds of that season are off."
        )
    weekly = []
    for week in range(1, WEEKS + 1):
        path = week_file(root, season, week)
        if not path.is_file():
            break
        weekly.append(_week_rows(path))
    book = AdpBook.from_dict(rewind_tables(json.loads(book_path.read_text()), season))
    model = max_rounds = team_range = split = None
    pack = folder / PACK
    if all((pack / name).is_file() for name in MODEL_FILES):
        model = load_model(pack / "archetypes.json")
        max_rounds = trained_max_rounds(pack)
        team_range = trained_team_range(pack)
        split = Split.from_info(json.loads((pack / "report.json").read_text())["info"])
    return SeasonData(
        season=season,
        projections=projections,
        stats=stats,
        book=book,
        model=model,
        max_rounds=max_rounds,
        team_range=team_range,
        weekly=weekly,
        split=split,
    )


# ------------------------------------------------------------------ the pack


def build_pack(
    drafts: Sequence[CorpusDraft] | Any, season: str, out: Path, models: Path | None = None
) -> list[str]:
    """Writes ``season``'s pack into the empty folder ``out``: the ADP book of the
    season's corpus drafts, week by week, and the pick model in ``models`` if given.
    Refuses a model whose report does not hold the season out. Returns the files."""
    season_dir(Path("."), season)  # a season rewinds cover
    book = AdpBook.build((d for d in drafts if d.season == season), DatasetConfig())
    tables = {
        k: v
        for k, v in book.to_dict(history=True).items()
        if k.split("/")[0].split("@")[0] == season
    }
    if not any("@" in key for key in tables):
        raise ValueError(f"the corpus has no {season} drafts with a start week to date ADP by")
    out.mkdir(parents=True, exist_ok=True)
    (out / BOOK).write_text(json.dumps(tables, separators=(",", ":")))
    written = [BOOK]
    if models is not None:
        info = json.loads((models / "report.json").read_text())["info"]
        split = Split.from_info(info)
        held_out = split.role_of(season, 1.0) != "train" and not (
            split.by_hash and split.test_season == season
        )
        if not held_out:
            raise ValueError(
                f"that pick model was trained on {season} drafts: train one that holds"
                f" {season} out (predict train --test-season {season})"
            )
        for name in MODEL_FILES:
            shutil.copyfile(models / name, out / name)
            written.append(name)
    return written


def zip_pack(folder: Path) -> bytes:
    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name in sorted(PACK_FILES):
            if (folder / name).is_file():
                bundle.write(folder / name, name)
    return buffer.getvalue()


def install_pack(root: Path, season: str, archive: IO[bytes]) -> list[str]:
    """Unpacks an uploaded pack and swaps it in for ``season``. Only the pack's own
    file names; nothing else in the zip. Raises :class:`UploadRejectedError`."""
    folder = season_dir(root, season)
    folder.mkdir(parents=True, exist_ok=True)
    new = Path(tempfile.mkdtemp(dir=folder, prefix="pack.new."))
    try:
        names = _unpack(archive, new)
        try:
            book = json.loads((new / BOOK).read_text())
            AdpBook.from_dict(book)
            if any(not key.startswith(season) for key in book):
                raise UploadRejectedError(f"the ADP book holds seasons other than {season}")
            if any(name in names for name in MODEL_FILES):
                if not all(name in names for name in MODEL_FILES):
                    raise UploadRejectedError(
                        "a pick model needs both archetypes.json and report.json"
                    )
                load_model(new / "archetypes.json")
                Split.from_info(json.loads((new / "report.json").read_text())["info"])
        except UploadRejectedError:
            raise
        except Exception as exc:
            raise UploadRejectedError("the pack's files could not be read") from exc
        live = folder / PACK
        old = folder / "pack.old"
        shutil.rmtree(old, ignore_errors=True)
        if live.exists():
            live.rename(old)
        new.rename(live)
        shutil.rmtree(old, ignore_errors=True)
        return names
    finally:
        shutil.rmtree(new, ignore_errors=True)


def _unpack(archive: IO[bytes], into: Path) -> list[str]:
    try:
        bundle = zipfile.ZipFile(archive)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise UploadRejectedError("the upload is not a zip file") from exc
    names: list[str] = []
    total = 0
    with bundle:
        entries = bundle.infolist()
        if len(entries) > len(PACK_FILES):
            raise UploadRejectedError("more files than a pack holds")
        for entry in entries:
            name = entry.filename
            if entry.is_dir() or name not in PACK_FILES or not FILE_NAME.fullmatch(name):
                raise UploadRejectedError(f"{name[:90]!r} is not a file a pack holds")
            if name in names:
                raise UploadRejectedError("a file name appears twice")
            total = _copy_entry(bundle, entry, into / name, total)
            names.append(name)
    if BOOK not in names:
        raise UploadRejectedError(f"no {BOOK} in the upload")
    return names
