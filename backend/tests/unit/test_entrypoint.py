"""The image's entrypoint keeps a PC deploy's bundle (models, research) on the volume, so
an automatic deploy from CI, which brings no models, still serves them
(docs/DEPLOY.md, "What a deploy brings along"). deploy/smoke-test.sh checks the same in
the built image; these run the script itself, quickly, on every change."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
ENTRYPOINT = ROOT / "backend" / "docker-entrypoint.sh"
COMMIT_PC = "a" * 64
COMMIT_CI = "b" * 64

SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(SH is None, reason="needs a POSIX shell")


def run(tmp_path: Path, bundle: Path, **env: str) -> tuple[dict[str, str], str]:
    """Runs the entrypoint as a non-root user (a stand-in ``id``) with ``env`` as its
    command; returns the ONTHECLOCK_ variables the script set or changed, and its output."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    fake_id = fake_bin / "id"
    fake_id.write_text("#!/bin/sh\necho 10001\n")
    fake_id.chmod(fake_id.stat().st_mode | stat.S_IEXEC)
    environment = {
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "ONTHECLOCK_BUNDLE_DIR": str(bundle),
        "ONTHECLOCK_DATA_DIR": str(tmp_path / "data"),
        **env,
    }
    assert SH is not None
    # Fixed arguments, no shell parsing: the repository's own script with "env" as its command.
    done = subprocess.run(  # noqa: S603
        [SH, str(ENTRYPOINT), "env"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    seen = {}
    lines = []
    for line in done.stdout.splitlines():
        name, sep, value = line.partition("=")
        if sep and name.startswith("ONTHECLOCK_") and environment.get(name) != value:
            seen[name] = value
        elif not sep or not name.isupper():
            lines.append(line)
    return seen, "\n".join(lines) + done.stderr


def pc_bundle(
    tmp_path: Path, *, items: tuple[str, ...] = ("models",), deploy_id: str | None = "d1"
) -> Path:
    """A bundle as deploy/railway-deploy.ps1 makes it (``deploy_id=None``: as the
    script made it before it wrote one)."""
    bundle = tmp_path / "pc"
    shutil.rmtree(bundle, ignore_errors=True)
    bundle.mkdir()
    for item in items:
        (bundle / item).mkdir()
        (bundle / item / "adp.json").write_text(f'{{"from": "{item}"}}')
    (bundle / "MANIFEST").write_text("".join(f"{item}\n" for item in items))
    (bundle / "commit").write_text(COMMIT_PC + "\n")
    if deploy_id is not None:
        (bundle / "DEPLOY_ID").write_text(deploy_id + "\n")
    return bundle


def ci_bundle(tmp_path: Path) -> Path:
    """A bundle as deploy/ci-deploy.sh makes it: the commit alone."""
    bundle = tmp_path / "ci"
    bundle.mkdir(exist_ok=True)
    (bundle / "commit").write_text(COMMIT_CI + "\n")
    return bundle


def test_a_pc_deploy_keeps_its_bundle_on_the_volume_and_serves_that(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, pc_bundle(tmp_path))
    kept = tmp_path / "data" / "bundle"
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(kept / "models")
    assert seen["ONTHECLOCK_MODEL_UPLOADS"] == "1"
    assert seen["ONTHECLOCK_DEPLOYED_COMMIT"] == COMMIT_PC
    assert (kept / "models" / "adp.json").read_text() == '{"from": "models"}'
    assert (kept / "MANIFEST").is_file()


def test_a_restart_of_the_same_deploy_keeps_models_uploaded_since(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    bundle = pc_bundle(tmp_path)
    run(tmp_path, bundle)
    uploaded = tmp_path / "data" / "bundle" / "models" / "adp.json"
    uploaded.write_text('{"from": "upload"}')  # what /api/v1/admin/models does
    run(tmp_path, bundle)  # Railway restarts or redeploys the same image
    assert uploaded.read_text() == '{"from": "upload"}'
    # A new deploy from the PC (a new DEPLOY_ID) does replace it.
    run(tmp_path, pc_bundle(tmp_path, deploy_id="d2"))
    assert uploaded.read_text() == '{"from": "models"}'


def test_a_bundle_without_a_deploy_id_is_copied_every_start(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    bundle = pc_bundle(tmp_path, deploy_id=None)
    run(tmp_path, bundle)
    kept = tmp_path / "data" / "bundle" / "models" / "adp.json"
    kept.write_text("changed")
    run(tmp_path, bundle)
    assert kept.read_text() == '{"from": "models"}'


def test_a_ci_deploy_serves_the_kept_bundle_with_its_own_commit(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path))
    seen, output = run(tmp_path, ci_bundle(tmp_path))
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "data" / "bundle" / "models")
    assert seen["ONTHECLOCK_DEPLOYED_COMMIT"] == COMMIT_CI
    assert "ONTHECLOCK_RESEARCH_DIR" not in seen
    assert "kept on the volume" in output


def test_a_new_pc_deploy_replaces_the_kept_bundle_whole(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path, items=("models", "research")))
    run(tmp_path, pc_bundle(tmp_path, items=("research",), deploy_id="d2"))
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert not (tmp_path / "data" / "bundle" / "models").exists()  # the new bundle had none
    assert seen["ONTHECLOCK_RESEARCH_DIR"] == str(tmp_path / "data" / "bundle" / "research")
    leftovers = {p.name for p in (tmp_path / "data").iterdir()}
    assert leftovers == {"bundle"}


def test_a_variable_set_on_the_server_wins(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path))
    seen, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_MODELS_DIR="/elsewhere")
    assert "ONTHECLOCK_MODELS_DIR" not in seen  # left as the server set it
    assert "ONTHECLOCK_MODEL_UPLOADS" not in seen  # the operator's folder is not replaced


def test_a_fresh_volume_takes_uploads_before_any_models_exist(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "data" / "bundle" / "models")
    assert seen["ONTHECLOCK_MODEL_UPLOADS"] == "1"


def test_without_a_volume_the_image_bundle_is_used(tmp_path: Path) -> None:
    seen, _ = run(tmp_path, pc_bundle(tmp_path))  # no data folder at all
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "pc" / "models")
    assert "ONTHECLOCK_MODEL_UPLOADS" not in seen
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert "ONTHECLOCK_MODELS_DIR" not in seen
    assert seen["ONTHECLOCK_DEPLOYED_COMMIT"] == COMMIT_CI


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_volume_it_cannot_write_does_not_stop_the_server(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    data.chmod(0o555)
    try:
        seen, output = run(tmp_path, pc_bundle(tmp_path))
    finally:
        data.chmod(0o755)
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "pc" / "models")
    assert "ONTHECLOCK_MODEL_UPLOADS" not in seen
    assert "WARNING" in output


def test_a_swap_interrupted_between_the_renames_is_put_back(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path))
    kept = tmp_path / "data" / "bundle"
    kept.rename(tmp_path / "data" / "bundle.old")  # where a crash would leave it
    seen, output = run(tmp_path, ci_bundle(tmp_path))
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(kept / "models")
    assert (kept / "models" / "adp.json").is_file()
    assert "interrupted" in output
    assert {p.name for p in (tmp_path / "data").iterdir()} == {"bundle"}


def test_past_drafts_use_the_volumes_list_when_none_was_deployed(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    data = tmp_path / "data"
    assert seen["ONTHECLOCK_PROFILE_EXCLUSIONS_FILE"] == str(data / "profile_exclusions")
    assert seen["ONTHECLOCK_PROFILE_SALT_FILE"] == str(data / "profile_salt")
    # Nothing is made: a missing list is an empty one, and the salt waits for an entry.
    assert not (data / "profile_exclusions").exists()
    assert not (data / "profile_salt").exists()


def test_a_deployed_list_wins_and_its_salt_is_left_to_the_server(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    bundle = pc_bundle(tmp_path)
    (bundle / "profile_exclusions").write_text("# list\n")
    seen, _ = run(tmp_path, bundle)
    kept = tmp_path / "data" / "bundle"
    assert seen["ONTHECLOCK_PROFILE_EXCLUSIONS_FILE"] == str(kept / "profile_exclusions")
    assert "ONTHECLOCK_PROFILE_SALT_FILE" not in seen


def test_a_list_or_salt_set_on_the_server_wins(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_PROFILE_EXCLUSIONS_FILE="/x")
    assert "ONTHECLOCK_PROFILE_EXCLUSIONS_FILE" not in seen
    assert "ONTHECLOCK_PROFILE_SALT_FILE" not in seen
    seen, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_PROFILE_SALT="ab" * 16)
    assert "ONTHECLOCK_PROFILE_SALT_FILE" not in seen


def test_captures_are_kept_on_the_volume_unless_the_server_says_otherwise(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert seen["ONTHECLOCK_CAPTURES_DIR"] == str(tmp_path / "data" / "captures")
    seen, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_CAPTURES_DIR="/elsewhere")
    assert "ONTHECLOCK_CAPTURES_DIR" not in seen  # left as the server set it


def test_without_a_volume_nothing_is_captured(tmp_path: Path) -> None:
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert "ONTHECLOCK_CAPTURES_DIR" not in seen


def test_earlier_scripts_are_kept_on_the_volume_unless_the_server_says_otherwise(
    tmp_path: Path,
) -> None:
    (tmp_path / "data").mkdir()
    env, _ = run(tmp_path, ci_bundle(tmp_path))
    assert env["ONTHECLOCK_EARLIER_ASSETS_DIR"] == str(tmp_path / "data" / "earlier_assets")
    env, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_EARLIER_ASSETS_DIR="/x")
    assert "ONTHECLOCK_EARLIER_ASSETS_DIR" not in env  # unchanged: the server's own
