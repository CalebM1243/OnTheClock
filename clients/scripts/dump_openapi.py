"""Write the backend's OpenAPI document, the contract the clients' types come from.

Run from ``backend/``:

    uv run python ../clients/scripts/dump_openapi.py ../clients/api

One file per area (a route's first tag), so two pull requests with new answers in
different areas don't edit the same file. A shape only one area uses is in that area's
file, and one that two or more use is in ``shared.json``. ``scripts/gen-api.mjs`` makes
``clients/src/core/api.gen.ts`` from the folder. CI runs this and fails if the folder is
out of date, so a change to a response shape can't reach ``main`` without the clients'
types (and their type-check) seeing it.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SHARED = "shared"
_REF = "#/components/schemas/"


def _refs(value: Any) -> Iterator[str]:
    """The names of the shapes a piece of the document points to, itself."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "$ref":
                yield item.removeprefix(_REF)
            else:
                yield from _refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _refs(item)


def _area(path: str, operation: dict[str, Any]) -> str:
    """The file a route goes in: its first tag, made safe as a name."""
    tags = operation.get("tags") or []
    name = re.sub(r"[^a-z0-9]+", "-", tags[0].lower()).strip("-") if tags else ""
    if not name or name == SHARED:
        sys.exit(f"{path}: give the route a tag (not {SHARED!r}), which names its file")
    return name


def split(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The document as one part per area, and ``shared``."""
    schemas = document["components"]["schemas"]
    paths: dict[str, dict[str, Any]] = {}
    users: dict[str, set[str]] = {name: set() for name in schemas}
    for path, operations in document["paths"].items():
        for method, operation in operations.items():
            area = _area(path, operation)
            paths.setdefault(area, {}).setdefault(path, {})[method] = operation
            waiting = list(_refs(operation))
            while waiting:
                name = waiting.pop()
                if area not in users[name]:
                    users[name].add(area)
                    waiting.extend(_refs(schemas[name]))
    parts: dict[str, dict[str, Any]] = {
        area: {"paths": found, "schemas": {}} for area, found in paths.items()
    }
    parts[SHARED] = {"info": document["info"], "openapi": document["openapi"], "schemas": {}}
    for name, schema in schemas.items():
        area = next(iter(users[name])) if len(users[name]) == 1 else SHARED
        parts[area]["schemas"][name] = schema
    return parts


def write(document: dict[str, Any], folder: Path) -> None:
    """The parts as files of ``folder``, which holds nothing else in JSON."""
    parts = split(document)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        if old.stem not in parts:
            old.unlink()
    for area, part in parts.items():
        text = json.dumps(part, indent=1, sort_keys=True) + "\n"
        (folder / f"{area}.json").write_text(text, encoding="utf-8", newline="\n")


def main() -> None:
    # Here, not above: the split is tested without building the app.
    from ontheclock.main import create_app

    out = Path(sys.argv[1])
    document = create_app().openapi()
    write(document, out)
    print(f"{len(document['components']['schemas'])} schemas -> {out}")


if __name__ == "__main__":
    main()
