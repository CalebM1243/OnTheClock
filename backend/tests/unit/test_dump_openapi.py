"""The description of the server's answers, split by area (#2172)."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from typing import Any

import pytest

_SCRIPT = Path(__file__).parents[3] / "clients" / "scripts" / "dump_openapi.py"
_SPEC = importlib.util.spec_from_file_location("dump_openapi", _SCRIPT)
assert _SPEC is not None
assert _SPEC.loader is not None
dump = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(dump)


def ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/components/schemas/{name}"}


def document(*routes: tuple[str, str, str], **shapes: Any) -> dict[str, Any]:
    """A description with routes of (path, tag, shape answered) and more shapes."""
    schemas = {answer: {"type": "object"} for _, _, answer in routes} | shapes
    paths = {path: {"get": {"tags": [tag], "answer": ref(name)}} for path, tag, name in routes}
    return {"info": {}, "openapi": "3.1.0", "paths": paths, "components": {"schemas": schemas}}


def test_a_shape_goes_with_the_one_area_that_uses_it_and_is_shared_by_two() -> None:
    parts = dump.split(
        document(
            ("/a", "power rankings", "A"),
            ("/b", "waivers", "B"),
            A={"items": ref("Own"), "other": ref("Both")},
            B={"items": ref("Both")},
            Own={},
            Both={"items": ref("Deep")},
            Deep={},
            Unused={},
        )
    )

    assert sorted(parts) == ["power-rankings", "shared", "waivers"]
    assert sorted(parts["power-rankings"]["schemas"]) == ["A", "Own"]
    assert sorted(parts["waivers"]["schemas"]) == ["B"]
    assert sorted(parts["shared"]["schemas"]) == ["Both", "Deep", "Unused"]


@pytest.mark.parametrize("tags", [[], ["shared"], ["!!"]])
def test_a_route_without_a_usable_tag_is_named(tags: list[str]) -> None:
    found = document(("/api/v1/new", "x", "A"))
    found["paths"]["/api/v1/new"]["get"]["tags"] = tags

    with pytest.raises(SystemExit, match="/api/v1/new: give the route a tag"):
        dump.split(found)


def test_an_area_that_is_gone_loses_its_file(tmp_path: Path) -> None:
    dump.write(document(("/a", "one", "A"), ("/b", "two", "B")), tmp_path)
    dump.write(document(("/a", "one", "A")), tmp_path)

    assert sorted(p.name for p in tmp_path.iterdir()) == ["one.json", "shared.json"]


def test_two_branches_with_new_routes_in_different_areas_merge(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        settings = ["user.name=t", "user.email=t@example.com", "commit.gpgsign=false"]
        command = ["git", *(part for s in settings for part in ("-c", s)), *args]
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True, timeout=60)  # noqa: S603

    base = [("/a", "alerts", "A"), ("/w", "waivers", "W")]

    def commit(*routes: tuple[str, str, str]) -> None:
        dump.write(document(*base, *routes), tmp_path)
        git("add", "-A")
        git("commit", "-qm", "routes")

    git("init", "-q", "-b", "main")
    commit()
    git("checkout", "-qb", "one")
    commit(("/a/new", "alerts", "NewAlert"))
    git("checkout", "-q", "main")
    commit(("/w/new", "waivers", "NewClaim"))
    git("merge", "-q", "--no-edit", "one")  # raises on a conflict

    assert "NewAlert" in (tmp_path / "alerts.json").read_text("utf-8")
    assert "NewClaim" in (tmp_path / "waivers.json").read_text("utf-8")
