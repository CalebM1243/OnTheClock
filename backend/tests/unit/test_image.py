"""What Railway's builder needs of the Dockerfile (it builds it, not CI's builder)."""

from __future__ import annotations

import re
from pathlib import Path

DOCKERFILE = Path(__file__).parents[2] / "Dockerfile"


def test_no_cache_mount_lacks_the_id_railway_requires() -> None:
    # Railway refuses `--mount=type=cache` without `id=s/<service-id>-...`, and a
    # service id can't be written into a shared file, so the image uses none.
    text = DOCKERFILE.read_text()
    assert not re.search(r"--mount=type=cache", text)
