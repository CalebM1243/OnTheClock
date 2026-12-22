from pathlib import Path
from typing import cast

import pytest

from tests.conftest import pytest_collection_modifyitems
from tests.heavy_first import HEAVY_FILES

TESTS = Path(__file__).parents[1]


class _Item:
    def __init__(self, path: Path, name: str) -> None:
        self.path = path
        self.name = name


def test_every_listed_slow_file_is_still_there() -> None:
    assert [name for name in HEAVY_FILES if not (TESTS / name).is_file()] == []
    assert len(set(HEAVY_FILES)) == len(HEAVY_FILES)


def test_slow_files_move_to_the_front_and_the_rest_keep_their_order() -> None:
    first, second = TESTS / HEAVY_FILES[0], TESTS / HEAVY_FILES[1]
    other, another = TESTS / "unit/test_zzz.py", TESTS / "unit/test_aaa.py"
    items = [
        _Item(other, "a"),
        _Item(second, "b1"),
        _Item(another, "c"),
        _Item(first, "d1"),
        _Item(second, "b2"),
        _Item(first, "d2"),
    ]
    pytest_collection_modifyitems(cast("list[pytest.Item]", items))
    assert [item.name for item in items] == ["d1", "d2", "b1", "b2", "a", "c"]
