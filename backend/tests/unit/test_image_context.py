"""Railway filters the uploaded snapshot with .dockerignore before reading railway.json
and the Dockerfile from it: both have to survive the filter."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parents[3]


def test_railway_can_see_its_config_and_the_dockerfile() -> None:
    lines = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()]
    assert "**" in lines  # an allow-list
    for path in ("railway.json", "backend/Dockerfile"):
        assert (ROOT / path).is_file()
        assert f"!{path}" in lines, f".dockerignore hides {path} from Railway"
