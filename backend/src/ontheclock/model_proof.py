"""What a new models folder needs before it may replace the live one, beyond the 12
replayed drafts of :mod:`ontheclock.model_replay` (docs/DEPLOY.md, "New models without
a deploy").

The 12 drafts only find a broken folder: their range is about 12 points or wider, so they
can't say which of two good folders drafts better. What a change needs depends on what it
is, told from the two folders (:func:`change_kind`):

* a **retrain** (the same recipe and the same parts): nothing more;
* a **repair** (only ``adp.json`` differs, and the request names the fault): a results
  file of at least 1,000 drafts, refused only when its whole range is below 0;
* a **new recipe** (anything else, or the live folder is not here): a results file of at
  least 1,600 drafts whose whole range is above -2.

The results file is :data:`~ontheclock.model_upload.PROOF_FILE` beside the folder's
model files. It is never sent and is not part of the folder's digest. ``ontheclock admin
models replay FOLDER --against FOLDER --proof`` writes it from made-up drafts; a test on
real drafts writes it with :func:`write_proof`.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ontheclock.model_upload import PROOF_FILE, folder_digest

FORMAT = 1
MAX_PROOF_BYTES = 16 * 1024
REPAIR_DRAFTS = 1000
RECIPE_DRAFTS = 1600
RECIPE_FLOOR = -2.0
"""Season points a draft: a new recipe's whole range must be above this."""
RECIPE_KEYS = (
    "adp_week_decay",
    "adp_kept_drafts",
    "split",
    "max_rounds",
    "min_teams",
    "max_teams",
)
PARTS = ("stacks", "leans", "format_start", "room_share", "switching")
KINDS = ("real", "made-up")


class ProofError(ValueError):
    """The folder has no results file that lets it go live. The message says why."""


@dataclass(frozen=True)
class Proof:
    """A large run of one folder against another, the same drafts for both."""

    format: int
    new_digest: str
    against_digest: str
    drafts: int
    mean: float
    """Season points a draft, new less the other."""
    low: float
    high: float
    """The 95% range of ``mean``."""
    early_new: int
    early_against: int
    """Drafts in which a kicker or defense led early."""
    kind: str
    """``"real"`` or ``"made-up"`` drafts."""
    played_at: str
    code: str
    """The commit that played them."""


def code_commit() -> str:
    """The commit of the code that is running (``"unknown"``: not a git checkout)."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return done.stdout.strip() or "unknown"


def new_proof(
    folder: Path,
    against: Path,
    *,
    drafts: int,
    mean: float,
    low: float,
    high: float,
    early_new: int,
    early_against: int,
    kind: str,
) -> Proof:
    """The proof of a run of ``folder`` against ``against`` that has just ended."""
    return Proof(
        format=FORMAT,
        new_digest=folder_digest(folder)[1],
        against_digest=folder_digest(against)[1],
        drafts=drafts,
        mean=mean,
        low=low,
        high=high,
        early_new=early_new,
        early_against=early_against,
        kind=kind,
        played_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code=code_commit(),
    )


def write_proof(folder: Path, proof: Proof) -> Path:
    """Written whole or not at all."""
    path = folder / PROOF_FILE
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(asdict(proof), indent=1) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _number(value: object) -> float | None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    try:
        return float(value)
    except OverflowError:
        return math.inf


def read_proof(folder: Path) -> Proof:
    """The folder's results file, checked for form (not yet against any folder)."""
    path = folder / PROOF_FILE
    if path.is_symlink() or not path.is_file():
        raise ProofError(f"it has no {PROOF_FILE}")
    if path.stat().st_size > MAX_PROOF_BYTES:
        raise ProofError(f"{PROOF_FILE} is too large")
    try:
        body: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise ProofError(f"{PROOF_FILE} is malformed (not JSON)") from exc
    names = {field.name for field in fields(Proof)}
    if not isinstance(body, dict) or set(body) != names:
        raise ProofError(f"{PROOF_FILE} is malformed (it must hold exactly {sorted(names)})")
    texts = ("new_digest", "against_digest", "kind", "played_at", "code")
    counts = ("drafts", "early_new", "early_against")
    ranged = {name: _number(body[name]) for name in ("mean", "low", "high")}
    if (
        body["format"] != FORMAT
        or not all(isinstance(body[name], str) and body[name] for name in texts)
        or not all(_is_count(body[name]) for name in counts)
        or body["kind"] not in KINDS
        or any(value is None for value in ranged.values())
    ):
        raise ProofError(f"{PROOF_FILE} is malformed (a value of the wrong sort)")
    if not all(value is not None and math.isfinite(value) for value in ranged.values()):
        raise ProofError(f"{PROOF_FILE} holds a number that is not finite")
    proof = Proof(**{**body, **ranged})
    if proof.low > proof.high:
        raise ProofError(f"{PROOF_FILE} has its low above its high")
    return proof


def _recipe(folder: Path) -> dict[str, Any] | None:
    """The training recipe the folder's report names (``None``: not all of it)."""
    try:
        info = json.loads((folder / "report.json").read_text(encoding="utf-8"))["info"]
        return {key: info[key] for key in RECIPE_KEYS}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


def _parts(folder: Path) -> set[str] | None:
    """Which optional parts the folder's pick model has set."""
    try:
        model = json.loads((folder / "archetypes.json").read_text(encoding="utf-8"))
        return {part for part in PARTS if model.get(part) is not None}
    except (OSError, ValueError, AttributeError, RecursionError):
        return None


def change_kind(folder: Path, live: Path | None, repairs: str) -> str:
    """``"retrain"``, ``"repair"`` or ``"new recipe"``. ``repairs``: the fault the
    request says it repairs (empty: none named)."""
    if live is None:
        return "new recipe"
    new, old = folder_digest(folder)[0], folder_digest(live)[0]
    differ = {name for name in new.keys() | old.keys() if new.get(name) != old.get(name)}
    # A training run rewrites its report and models: tables changed alone are a repair.
    if differ == {"adp.json"}:
        return "repair" if repairs.strip() else "new recipe"
    recipe, parts = _recipe(folder), _parts(folder)
    same = recipe is not None and recipe == _recipe(live)
    return "retrain" if same and parts is not None and parts == _parts(live) else "new recipe"


def require_proof(
    folder: Path, live: Path | None, new_digest: str, live_digest: str, repairs: str = ""
) -> str:
    """Raises :class:`ProofError` when ``folder`` may not replace the live models (whose
    digest is ``live_digest``, held here by ``live`` if at all); else what was checked."""
    kind = change_kind(folder, live, repairs)
    if kind == "retrain":
        return "a retrain: the same recipe and parts, so no large run is needed"
    needed = REPAIR_DRAFTS if kind == "repair" else RECIPE_DRAFTS
    what = f"a {kind} needs a results file of at least {needed:,} drafts"
    try:
        proof = read_proof(folder)
    except ProofError as exc:
        raise ProofError(f"{what}, and {exc}") from exc
    if proof.new_digest != new_digest:
        raise ProofError(f"{what}, and this one was made for a different new folder")
    if proof.against_digest != live_digest:
        raise ProofError(f"{what}, and this one compared with other models than the live ones")
    if proof.drafts < needed:
        raise ProofError(f"{what}, and this one has {proof.drafts:,}")
    ran = (
        f"{proof.drafts:,} {proof.kind} drafts {proof.mean:+.1f} season points a draft, "
        f"range {proof.low:+.1f} to {proof.high:+.1f}"
    )
    if kind == "repair" and proof.high < 0:
        raise ProofError(f"the repair loses points for sure: {ran}")
    if kind == "new recipe" and proof.low <= RECIPE_FLOOR:
        raise ProofError(
            f"a new recipe needs its whole range above {RECIPE_FLOOR:g}, and it has {ran}"
        )
    return f"a {kind}: {ran}"
