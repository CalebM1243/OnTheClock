"""Print pip constraints (``name==version``) for every PyPI package in a uv.lock.

deploy/job-runner-task.ps1 uses it where uv is not installed: ``pip install -c`` with
this output installs the backend with the same versions CI tested (uv.lock), not
whatever is newest that day. Packages that do not come from a registry (the backend
itself, installed editable) are left out, and so is a package the lock lists at two
versions (one per Python version): pip would refuse two pins for one name.

    python deploy/lock-constraints.py backend/uv.lock > constraints.txt
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path


def constraints(lock_text: str) -> list[str]:
    lock = tomllib.loads(lock_text)
    versions: dict[str, set[str]] = {}
    for package in lock.get("package", []):
        source = package.get("source", {})
        if "registry" not in source or "version" not in package:
            continue
        versions.setdefault(package["name"], set()).add(package["version"])
    return [f"{name}=={next(iter(v))}" for name, v in sorted(versions.items()) if len(v) == 1]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: lock-constraints.py <uv.lock>", file=sys.stderr)
        return 2
    lines = constraints(Path(argv[0]).read_text(encoding="utf-8"))
    if not lines:
        print(f"no registry packages in {argv[0]}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
