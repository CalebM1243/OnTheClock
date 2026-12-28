"""The container runs the entrypoint with /bin/sh: Windows line endings would stop it."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.rule

ROOT = Path(__file__).parents[3]


def test_shell_scripts_are_kept_with_unix_line_endings() -> None:
    rules = (ROOT / ".gitattributes").read_text().splitlines()
    assert "*.sh text eol=lf" in rules
    for script in (ROOT / "backend" / "docker-entrypoint.sh", ROOT / "deploy" / "smoke-test.sh"):
        assert b"\r\n" not in script.read_bytes()


def test_the_deploy_script_archives_without_line_ending_conversion() -> None:
    text = (ROOT / "deploy" / "railway-deploy.ps1").read_text()
    assert "git -c core.autocrlf=false archive" in text
