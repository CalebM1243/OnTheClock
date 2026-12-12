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


def pc_bundle(tmp_path: Path, *, items: tuple[str, ...] = ("models",)) -> Path:
    """A bundle as deploy/railway-deploy.ps1 makes it."""
    bundle = tmp_path / "pc"
    shutil.rmtree(bundle, ignore_errors=True)
    bundle.mkdir()
    for item in items:
        (bundle / item).mkdir()
        (bundle / item / "adp.json").write_text(f'{{"from": "{item}"}}')
    (bundle / "MANIFEST").write_text("".join(f"{item}\n" for item in items))
    (bundle / "commit").write_text(COMMIT_PC + "\n")
    return bundle


def ci_bundle(tmp_path: Path) -> Path:
    """A bundle as deploy/ci-deploy.sh makes it: the commit alone."""
    bundle = tmp_path / "ci"
    bundle.mkdir(exist_ok=True)
    (bundle / "commit").write_text(COMMIT_CI + "\n")
    return bundle


def test_a_pc_deploy_serves_its_bundle_and_keeps_it_on_the_volume(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    seen, _ = run(tmp_path, pc_bundle(tmp_path))
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "pc" / "models")
    assert seen["ONTHECLOCK_DEPLOYED_COMMIT"] == COMMIT_PC
    kept = tmp_path / "data" / "bundle"
    assert (kept / "models" / "adp.json").read_text() == '{"from": "models"}'
    assert (kept / "MANIFEST").is_file()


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
    run(tmp_path, pc_bundle(tmp_path, items=("research",)))
    seen, _ = run(tmp_path, ci_bundle(tmp_path))
    assert "ONTHECLOCK_MODELS_DIR" not in seen  # the new bundle had none
    assert seen["ONTHECLOCK_RESEARCH_DIR"] == str(tmp_path / "data" / "bundle" / "research")
    leftovers = {p.name for p in (tmp_path / "data").iterdir()}
    assert leftovers == {"bundle"}


def test_a_variable_set_on_the_server_wins(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path))
    seen, _ = run(tmp_path, ci_bundle(tmp_path), ONTHECLOCK_MODELS_DIR="/elsewhere")
    assert "ONTHECLOCK_MODELS_DIR" not in seen  # left as the server set it


def test_without_a_volume_the_image_bundle_is_used(tmp_path: Path) -> None:
    seen, _ = run(tmp_path, pc_bundle(tmp_path))  # no data folder at all
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "pc" / "models")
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
    assert "WARNING" in output


def test_a_swap_interrupted_between_the_renames_still_serves_the_bundle(
    tmp_path: Path,
) -> None:
    (tmp_path / "data").mkdir()
    run(tmp_path, pc_bundle(tmp_path))
    kept = tmp_path / "data" / "bundle"
    kept.rename(tmp_path / "data" / "bundle.old")  # where a crash would leave it
    seen, output = run(tmp_path, ci_bundle(tmp_path))
    assert seen["ONTHECLOCK_MODELS_DIR"] == str(tmp_path / "data" / "bundle.old" / "models")
    assert "interrupted" in output
    # The next PC deploy puts it back in place.
    run(tmp_path, pc_bundle(tmp_path))
    assert {p.name for p in (tmp_path / "data").iterdir()} == {"bundle"}
