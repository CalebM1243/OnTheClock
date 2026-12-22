from pathlib import Path

from tests.heavy_first import HEAVY_FILES


def test_every_listed_slow_file_is_still_there() -> None:
    tests = Path(__file__).parents[1]
    assert [name for name in HEAVY_FILES if not (tests / name).is_file()] == []
    assert len(set(HEAVY_FILES)) == len(HEAVY_FILES)
