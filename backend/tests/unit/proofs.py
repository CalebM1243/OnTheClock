"""A made-up results file of a large run, for the model tests."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from ontheclock.model_proof import Proof
from ontheclock.model_upload import PROOF_FILE, folder_digest


def prove_it(folder: Path, **changed: object) -> None:
    """A results file for ``folder`` against its neighbour ``models-live``."""
    live = folder.parent / "models-live"
    proof = Proof(
        format=1,
        new_digest=folder_digest(folder)[1],
        against_digest=folder_digest(live)[1] if live.is_dir() else "",
        drafts=1600,
        mean=0.5,
        low=-0.4,
        high=1.2,
        early_new=1,
        early_against=1,
        kind="made-up",
        played_at="2026-12-31T00:00:00+00:00",
        code="abc",
    )
    body = {**asdict(proof), **changed}
    (folder / PROOF_FILE).write_text(json.dumps(body))
