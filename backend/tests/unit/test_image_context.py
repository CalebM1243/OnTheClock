"""Railway filters the uploaded snapshot with .dockerignore, gitignore-style, before it
reads the Dockerfile from it. Check the file under those rules (with
git itself); CI's image build checks it under Docker's."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]

KEPT = [
    "backend/Dockerfile",
    "backend/pyproject.toml",
    "backend/uv.lock",
    "backend/README.md",
    "backend/docker-entrypoint.sh",
    "backend/src/ontheclock/main.py",
    "clients/package.json",
    "clients/src/core/view.ts",
    "deploy/bundle/models/model.npz",
    "deploy/bundle/MANIFEST",
    "deploy/bundle/commit",
    "deploy/bundle/DEPLOY_ID",
]
DROPPED = [
    "data/corpus/shard.gz",
    "models/old.npz",
    ".env",
    "backend/.env",
    "backend/tests/unit/test_x.py",
    "backend/.venv/bin/python",
    "backend/src/ontheclock/__pycache__/main.cpython-313.pyc",
    "clients/node_modules/vite/index.js",
    "clients/dist/dashboard/index.html",
    "deploy/railway-deploy.ps1",
    "deploy/ci-deploy.sh",
    "deploy/model-promote-task.ps1",
    "deploy/setup-pc.ps1",
    "deploy/tests/railway-deploy.tests.ps1",
    ".railway/railway.ts",
    ".railway/node_modules/railway/package.json",
    "railway.json",
    ".git/config",
]


GIT = shutil.which("git")


@pytest.mark.skipif(GIT is None, reason="needs git")
def test_railway_keeps_what_the_build_needs_and_nothing_else(tmp_path: Path) -> None:
    assert GIT is not None
    # Fixed arguments, no shell: git is only asked which made-up paths it ignores.
    subprocess.run([GIT, "init", "-q", str(tmp_path)], check=True, timeout=30)  # noqa: S603
    shutil.copy(ROOT / ".dockerignore", tmp_path / ".gitignore")
    paths = [path for path in KEPT + DROPPED if not path.startswith(".git/")]
    result = subprocess.run(  # noqa: S603
        [GIT, "check-ignore", "--no-index", "--stdin"],
        cwd=tmp_path,
        input="\n".join(paths),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    ignored = set(result.stdout.split())
    assert [path for path in KEPT if path in ignored] == []
    assert [path for path in paths if path in DROPPED and path not in ignored] == []
