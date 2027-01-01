"""Edges of putting new models on a running server: the upload's limits, folders left by an
earlier try, and what a results file of a large run may hold."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ontheclock import model_proof, model_upload
from ontheclock.model_proof import (
    MAX_PROOF_BYTES,
    RECIPE_FLOOR,
    Proof,
    ProofError,
    change_kind,
    code_commit,
    new_proof,
    read_proof,
    require_proof,
    write_proof,
)
from ontheclock.model_upload import (
    PROOF_FILE,
    ModelSwapper,
    UploadRejectedError,
    folder_digest,
    model_files,
    unpack,
)
from ontheclock.sessions.predictions import ModelStore
from tests.unit.test_model_upload import write_models, zip_of, zipped

# ----------------------------------------------------------------------- limits

PAIR: dict[str, bytes | str] = {"adp.json": "a" * 60, "archetypes.json": "b" * 40}


def test_a_folder_of_exactly_the_limits_is_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_upload, "MAX_FILES", 2)
    monkeypatch.setattr(model_upload, "MAX_FILE_BYTES", 60)
    monkeypatch.setattr(model_upload, "MAX_TOTAL_BYTES", 100)
    assert unpack(zipped(PAIR), tmp_path) == ["adp.json", "archetypes.json"]


@pytest.mark.parametrize(("one", "all_of_them"), [(59, 100), (60, 99), (100, 99)])
def test_one_byte_over_a_limit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one: int, all_of_them: int
) -> None:
    """Each file on its own, and all of them together."""
    monkeypatch.setattr(model_upload, "MAX_FILE_BYTES", one)
    monkeypatch.setattr(model_upload, "MAX_TOTAL_BYTES", all_of_them)
    with pytest.raises(UploadRejectedError, match="larger"):
        unpack(zipped(PAIR), tmp_path)


def test_only_plain_files_are_a_folders_models(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text("{}")
    (tmp_path / "dir.json").mkdir()
    (tmp_path / "link.json").symlink_to(tmp_path / "a.json")
    (tmp_path / PROOF_FILE).write_text("{}")
    (tmp_path / "notes.md").write_text("x")
    assert [p.name for p in model_files(tmp_path)] == ["a.json"]


# ------------------------------------------------------------- earlier tries


@pytest.fixture
def live(tmp_path: Path) -> Path:
    return write_models(tmp_path / "data" / "bundle" / "models", strength=8.0)


def another(tmp_path: Path, strength: float) -> Path:
    return write_models(tmp_path / "pc" / str(strength), strength=strength)


def test_uploads_one_after_another_and_over_what_a_stop_left(tmp_path: Path, live: Path) -> None:
    swapper = ModelSwapper(live, ModelStore(live))
    swapper.upload(zip_of(another(tmp_path, 2.0)))
    # Left by an upload a stop cut short while it was unpacking.
    left = live.with_name("models.new")
    left.mkdir()
    (left / "adp.json").write_text("half")
    third = another(tmp_path, 3.0)
    assert swapper.upload(zip_of(third)).digest == folder_digest(third)[1]
    assert (
        folder_digest(live.with_name("models.prev"))[1] == folder_digest(another(tmp_path, 2.0))[1]
    )
    assert (live.parent / "MANIFEST").read_text().split() == ["models"]  # said once


def test_a_rollback_over_a_folder_an_earlier_one_left(tmp_path: Path, live: Path) -> None:
    first = folder_digest(live)[1]
    swapper = ModelSwapper(live, ModelStore(live))
    swapper.upload(zip_of(another(tmp_path, 2.0)))
    left = live.with_name("models.swap")
    left.mkdir()
    (left / "adp.json").write_text("half")
    assert swapper.rollback().digest == first
    assert not left.exists()


def test_a_rollback_to_a_folder_that_no_longer_loads_keeps_the_live_one(
    tmp_path: Path, live: Path
) -> None:
    swapper = ModelSwapper(live, ModelStore(live))
    info = swapper.upload(zip_of(another(tmp_path, 2.0)))
    (live.with_name("models.prev") / "archetypes.json").write_text("garbage")
    with pytest.raises(UploadRejectedError, match="do not load"):
        swapper.rollback()
    assert folder_digest(live)[1] == info.digest


def test_the_new_models_are_loaded_by_the_swap_itself(tmp_path: Path, live: Path) -> None:
    store = ModelStore(live)
    swapper = ModelSwapper(live, store)
    swapper.upload(zip_of(another(tmp_path, 2.0)))
    shutil.rmtree(live)
    assert store.loaded()  # held already: the next prediction reads nothing


def test_a_start_with_nothing_cut_short_moves_nothing(tmp_path: Path, live: Path) -> None:
    ModelSwapper(live, ModelStore(live)).upload(zip_of(another(tmp_path, 2.0)))
    # Both a folder to go back to and a stray one: neither is put anywhere.
    shutil.copytree(live, live.with_name("models.swap"))
    before = folder_digest(live.with_name("models.prev"))[1]
    ModelSwapper(live, ModelStore(live))
    assert folder_digest(live.with_name("models.prev"))[1] == before
    assert live.with_name("models.swap").is_dir()


def test_a_repair_at_start_drops_what_was_already_read(tmp_path: Path, live: Path) -> None:
    ModelSwapper(live, ModelStore(live)).upload(zip_of(another(tmp_path, 2.0)))
    store = ModelStore(live)
    read = store.loaded()[0]
    live.rename(live.with_name("models.new"))
    ModelSwapper(live, store)
    assert store.loaded()[0] is not read


# ---------------------------------------------------------------- results files


def proof(**changes: Any) -> Proof:
    kept = Proof(
        format=model_proof.FORMAT,
        new_digest="new",
        against_digest="live",
        drafts=10_000_000,
        mean=1.0,
        low=0.5,
        high=1.5,
        early_new=0,
        early_against=0,
        kind=model_proof.KINDS[0],
        played_at="2027-01-01T00:00:00+00:00",
        code="abc",
    )
    return replace(kept, **changes)


def written(folder: Path, body: object) -> Path:
    (folder / PROOF_FILE).write_text(json.dumps(body))
    return folder


def test_a_results_file_reads_back_with_counts_of_none(tmp_path: Path) -> None:
    write_proof(tmp_path, proof(low=1.0, high=1.0))
    assert read_proof(tmp_path) == proof(low=1.0, high=1.0)


@pytest.mark.parametrize(
    "changes",
    [
        {"early_new": -1},
        {"drafts": True},
        {"drafts": 1.5},
        {"code": ""},
        {"code": 7},
        {"played_at": None},
        {"mean": True},
        {"kind": "guessed"},
        {"format": 999},
    ],
)
def test_a_value_of_the_wrong_sort_is_refused(tmp_path: Path, changes: dict[str, object]) -> None:
    written(tmp_path, {**asdict(proof()), **changes})
    with pytest.raises(ProofError, match="wrong sort"):
        read_proof(tmp_path)


def test_a_list_of_the_names_is_not_a_results_file(tmp_path: Path) -> None:
    written(tmp_path, list(asdict(proof())))
    with pytest.raises(ProofError, match="exactly"):
        read_proof(tmp_path)


def test_a_results_file_reached_through_a_link_is_not_read(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    write_proof(tmp_path / "real", proof())
    (tmp_path / PROOF_FILE).symlink_to(tmp_path / "real" / PROOF_FILE)
    with pytest.raises(ProofError, match="has no"):
        read_proof(tmp_path)


def test_how_large_a_results_file_may_be(tmp_path: Path) -> None:
    text = json.dumps(asdict(proof()))
    path = tmp_path / PROOF_FILE
    path.write_text(text.ljust(MAX_PROOF_BYTES))
    assert read_proof(tmp_path) == proof()
    path.write_text(text.ljust(MAX_PROOF_BYTES + 1))
    with pytest.raises(ProofError, match="too large"):
        read_proof(tmp_path)


def repaired(tmp_path: Path) -> tuple[Path, Path]:
    live = write_models(tmp_path / "live")
    new = shutil.copytree(live, tmp_path / "new")
    (new / "adp.json").write_text((live / "adp.json").read_text() + "\n")
    return new, live


def recipe_change(tmp_path: Path) -> tuple[Path, Path]:
    live = write_models(tmp_path / "live")
    new = write_models(tmp_path / "new", strength=2.0)
    report = json.loads((new / "report.json").read_text())
    report["info"]["split"] = "another"
    (new / "report.json").write_text(json.dumps(report))
    return new, live


def test_a_repair_that_may_be_level_passes(tmp_path: Path) -> None:
    new, live = repaired(tmp_path)
    write_proof(new, proof(low=-3.0, mean=-1.0, high=0.0))
    assert require_proof(new, live, "new", "live", "thin tables").startswith("a repair")


@pytest.mark.parametrize(("low", "passes"), [(RECIPE_FLOOR, False), (RECIPE_FLOOR + 0.01, True)])
def test_a_new_recipes_range_must_clear_the_floor(tmp_path: Path, low: float, passes: bool) -> None:
    new, live = recipe_change(tmp_path)
    write_proof(new, proof(low=low, mean=-1.0, high=-0.5))
    if passes:
        assert require_proof(new, live, "new", "live").startswith("a new recipe")
    else:
        with pytest.raises(ProofError, match="whole range"):
            require_proof(new, live, "new", "live")


@pytest.mark.parametrize("name", ["report.json", "archetypes.json"])
def test_two_folders_that_both_cannot_say_are_not_a_retrain(tmp_path: Path, name: str) -> None:
    live = write_models(tmp_path / "live")
    new = write_models(tmp_path / "new", strength=2.0)
    for folder in (live, new):
        (folder / name).write_text("not json")
    assert change_kind(new, live, "") == "new recipe"


def test_the_commit_that_played_the_drafts(monkeypatch: pytest.MonkeyPatch) -> None:
    said = ["abc123\n"]
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=said[0]))
    assert code_commit() == "abc123"
    said[0] = "\n"
    assert code_commit() == "unknown"


@pytest.mark.parametrize("error", [FileNotFoundError("git"), subprocess.TimeoutExpired("git", 30)])
def test_no_git_is_said_as_unknown(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    def fail(*_: object, **__: object) -> None:
        raise error

    monkeypatch.setattr(subprocess, "run", fail)
    assert code_commit() == "unknown"


def test_a_new_proof_names_both_folders(tmp_path: Path) -> None:
    new, live = repaired(tmp_path)
    made = new_proof(
        new, live, drafts=5, mean=0, low=0, high=0, early_new=0, early_against=0, kind="real"
    )
    assert (made.new_digest, made.against_digest) == (folder_digest(new)[1], folder_digest(live)[1])
