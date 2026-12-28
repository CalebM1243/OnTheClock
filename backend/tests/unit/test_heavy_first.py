import zlib
from pathlib import Path
from typing import cast

import pytest

from tests.conftest import pytest_collection_modifyitems, pytest_ignore_collect
from tests.heavy_first import FIRST_SHARD_EXTRA, HEAVY_FILES, shard_of

TESTS = Path(__file__).parents[1]


class _Item:
    def __init__(self, path: Path, name: str) -> None:
        self.path = path
        self.name = name


def test_every_listed_slow_file_is_still_there() -> None:
    assert [name for name in HEAVY_FILES if not (TESTS / name).is_file()] == []
    assert list(HEAVY_FILES.values()) == sorted(HEAVY_FILES.values(), reverse=True)


@pytest.fixture(autouse=True)
def _unsharded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OTC_TEST_SHARD", raising=False)


def test_slow_files_move_to_the_front_and_the_rest_keep_their_order() -> None:
    first, second = (TESTS / name for name in list(HEAVY_FILES)[:2])
    other, another = TESTS / "unit/test_zzz.py", TESTS / "unit/test_aaa.py"
    items = [
        _Item(other, "a"),
        _Item(second, "b1"),
        _Item(another, "c"),
        _Item(first, "d1"),
        _Item(second, "b2"),
        _Item(first, "d2"),
    ]
    config = cast("pytest.Config", None)  # only read when sharding
    pytest_collection_modifyitems(config, cast("list[pytest.Item]", items))
    assert [item.name for item in items] == ["d1", "d2", "b1", "b2", "a", "c"]


def _files() -> list[str]:
    return sorted(path.relative_to(TESTS).as_posix() for path in TESTS.rglob("test_*.py"))


@pytest.mark.parametrize("shards", [2, 4, 6])
def test_the_shards_run_every_file_once_and_are_balanced(shards: int) -> None:
    files = _files()
    parts = [[name for name in files if shard_of(name, shards) == n] for n in range(1, shards + 1)]
    assert sorted(name for part in parts for name in part) == files
    assert all(parts)
    loads = [sum(HEAVY_FILES.get(name, 0) for name in part) for part in parts]
    loads[0] += FIRST_SHARD_EXTRA
    assert max(loads) - min(loads) <= max(HEAVY_FILES.values())


class _Hook:
    def __init__(self) -> None:
        self.left: list[_Item] = []

    def pytest_deselected(self, items: list[_Item]) -> None:
        self.left += items


class _Config:
    def __init__(self) -> None:
        self.hook = _Hook()


def test_a_shard_keeps_only_its_files(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    for number in (1, 2, 3, 4):
        monkeypatch.setenv("OTC_TEST_SHARD", f"{number}/4")
        items = [_Item(TESTS / name, name) for name in _files()]
        config = _Config()
        pytest_collection_modifyitems(
            cast("pytest.Config", config), cast("list[pytest.Item]", items)
        )
        assert all(shard_of(item.name, 4) == number for item in items)
        assert len(items) + len(config.hook.left) == len(_files())
        seen += [item.name for item in items]
    assert sorted(seen) == _files()


def test_a_shard_does_not_even_import_the_others_files(monkeypatch: pytest.MonkeyPatch) -> None:
    config = cast("pytest.Config", None)
    helpers = [TESTS / "factories.py", TESTS / "unit", TESTS.parent / "test_outside.py"]
    for number in (1, 2, 3):
        monkeypatch.setenv("OTC_TEST_SHARD", f"{number}/3")
        opened = [name for name in _files() if not pytest_ignore_collect(TESTS / name, config)]
        assert opened == [name for name in _files() if shard_of(name, 3) == number]
        assert [pytest_ignore_collect(path, config) for path in helpers] == [None] * 3
    monkeypatch.delenv("OTC_TEST_SHARD")
    assert not any(pytest_ignore_collect(TESTS / name, config) for name in _files())


@pytest.mark.parametrize("shard", ["0/2", "3/2", "2", "a/b", "1/0"])
def test_a_wrong_shard_stops_the_run(shard: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTC_TEST_SHARD", shard)
    with pytest.raises(pytest.UsageError):
        pytest_collection_modifyitems(cast("pytest.Config", _Config()), [])


def test_files_not_listed_reach_both_shards_and_always_the_same_one() -> None:
    names = [f"unit/test_made_up_{n}.py" for n in range(40)]
    shards = [shard_of(name, 2) for name in names]
    assert set(shards) == {1, 2}
    assert [shard_of(name, 2) for name in names] == shards
    # Fixed by the name alone: not by the run, the machine or Python's hash seed.
    assert [shard_of(f"unit/test_{n}.py", 2) for n in "abcdef"] == [
        zlib.crc32(f"unit/test_{n}.py".encode()) % 2 + 1 for n in "abcdef"
    ]


def test_the_six_parts_listed_load_about_the_same() -> None:
    """The slowest part decides how long the checks take (12-23: 304 to 471 s, the old
    list). The listed files alone leave the parts within 10 s of each other."""
    loads = [FIRST_SHARD_EXTRA, 0, 0, 0, 0, 0]
    for name, seconds in HEAVY_FILES.items():
        loads[shard_of(name, 6) - 1] += seconds
    assert max(loads) - min(loads) <= 20
