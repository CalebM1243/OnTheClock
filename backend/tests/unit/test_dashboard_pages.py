"""The server's list of pages: the build's ``pages.json``, or the source files without one."""

from __future__ import annotations

import json
from pathlib import Path

from ontheclock import pages
from ontheclock.problems.names import PAGES, page_label

SOURCE = Path(__file__).resolve().parents[3] / "clients" / "src" / "dashboard"


def test_every_page_that_describes_itself_can_be_named_in_a_report() -> None:
    files = [SOURCE / "page.json", *SOURCE.glob("*/page.json")]
    assert len(files) > 20
    for file in files:
        facts = json.loads(file.read_text(encoding="utf-8"))
        name = facts.get("id", file.parent.name)
        assert name in PAGES
        assert page_label(name) == facts["report"]


def test_the_built_list_is_used_and_the_source_files_without_one(tmp_path: Path) -> None:
    assert {page.id for page in pages.load(tmp_path)} >= {"panel", "league", "board"}
    row = {"id": "byes", "file": "byes/index.html", "report": "Byes", "listed": None}
    (tmp_path / "pages.json").write_text(json.dumps([{**row, "preview": True}]), encoding="utf-8")
    assert [page.id for page in pages.load(tmp_path)] == ["byes"]
    assert pages.load(None, tmp_path / "nowhere") == ()
