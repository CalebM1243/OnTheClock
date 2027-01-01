"""The exclusion list: people who asked not to be profiled."""

from __future__ import annotations

import stat
import sys
from pathlib import Path

import pytest

from ontheclock import privacy
from ontheclock.prediction.corpus import UserHasher
from ontheclock.privacy import ExclusionList

pytestmark = pytest.mark.rule

ANNA, BEN = "800000000000000001", "800000000000000002"


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "list" / "exclusions", tmp_path / "list" / "salt"


def test_an_empty_list_excludes_nobody_and_leaves_no_file(files: tuple[Path, Path]) -> None:
    path, salt = files
    empty = ExclusionList.load(path, salt_file=salt)
    assert len(empty) == 0
    assert not empty.excludes(ANNA)
    assert empty.excluded([ANNA, BEN, None]) == frozenset()
    # Checking the list must not create a salt, or anything else.
    assert not salt.exists()
    assert not path.parent.exists()


def test_an_account_that_was_added_is_excluded_from_then_on(files: tuple[Path, Path]) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    assert exclusions.add(ANNA) is True
    assert exclusions.add(ANNA) is False  # already there
    assert exclusions.add(f" {ANNA} ") is False  # the same account, typed with spaces
    exclusions.save(path)
    again = ExclusionList.load(path, salt_file=salt)
    assert len(again) == 1
    assert again.excludes(ANNA)
    assert not again.excludes(BEN)
    assert not again.excludes(None)
    assert not again.excludes("")
    assert again.excluded([ANNA, BEN, None, ""]) == frozenset({ANNA})


def test_an_account_can_be_taken_off_again(files: tuple[Path, Path]) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    assert exclusions.remove(ANNA) is False  # an empty list: nothing to do, no salt made
    assert not salt.exists()
    exclusions.add(ANNA)
    exclusions.add(BEN)
    assert exclusions.remove(ANNA) is True
    assert exclusions.remove(ANNA) is False
    exclusions.save(path)
    again = ExclusionList.load(path, salt_file=salt)
    assert not again.excludes(ANNA)
    assert again.excludes(BEN)


def test_the_file_holds_keyed_hashes_and_is_private(files: tuple[Path, Path]) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.add(BEN)
    exclusions.save(path)
    text = path.read_text()
    assert ANNA not in text
    assert BEN not in text
    lines = text.splitlines()
    assert lines[0].startswith("#")
    assert lines[1].startswith("# salt-check: ")
    assert lines[2:] == sorted(lines[2:])  # no order of arrival to read anything from
    assert len(lines) == 4
    assert all(len(line) == 16 for line in lines[2:])
    if sys.platform != "win32":  # Windows has no owner-only mode bits to check
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(salt.stat().st_mode) == 0o600
    assert not path.with_name(path.name + ".tmp").exists()
    # Not the plain hash, and not the corpus hash: it can't be matched without this salt.
    other_salt = UserHasher(b"x" * 32)
    assert other_salt(ANNA) not in lines


def test_a_list_read_with_another_salt_is_refused_not_silently_empty(
    files: tuple[Path, Path], tmp_path: Path
) -> None:
    """Under another salt no entry matches. Reading the list anyway would profile the
    people who opted out, with nothing to show that anything went wrong."""
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    other_salt = tmp_path / "another-salt"
    other_salt.write_text("ab" * 32 + "\n")
    with pytest.raises(ValueError, match="written with a different salt") as refused:
        ExclusionList.load(path, salt_file=other_salt)
    assert "ab" * 8 not in str(refused.value)  # the message names files, not secrets
    # The right salt still reads it.
    assert ExclusionList.load(path, salt_file=salt).excludes(ANNA)


def test_the_salt_can_come_from_the_environment(
    files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, salt = files
    monkeypatch.setenv(privacy.SALT_ENV, "cd" * 32)
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    assert not salt.exists()
    assert ExclusionList.load(path, salt_file=salt).excludes(ANNA)


def test_a_changed_environment_salt_does_not_turn_the_list_off(
    files: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reviewer's case: the list was written with the salt file, then the server is
    started with ``ONTHECLOCK_PROFILE_SALT`` set to something else."""
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    monkeypatch.setenv(privacy.SALT_ENV, "ef" * 32)
    with pytest.raises(ValueError, match=privacy.SALT_ENV):
        ExclusionList.load(path, salt_file=salt)
    monkeypatch.setenv(privacy.SALT_ENV, salt.read_text().strip())
    assert ExclusionList.load(path, salt_file=salt).excludes(ANNA)
    monkeypatch.delenv(privacy.SALT_ENV)
    assert ExclusionList.load(path, salt_file=salt).excludes(ANNA)


def test_the_salt_check_gives_nothing_away(files: tuple[Path, Path]) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    lines = path.read_text().splitlines()
    assert lines[1] == f"# salt-check: {exclusions.salt_check()}"
    check = exclusions.salt_check()
    assert len(check) == 16
    assert check not in salt.read_text()
    assert check not in lines[2:]  # it is not an entry and can't be taken for one
    assert not exclusions.excludes(check)
    # Same salt, same check; another salt, another check.
    assert ExclusionList(salt_file=salt).salt_check() == check
    another = salt.with_name("another")
    assert ExclusionList(salt_file=another).salt_check() != check


def test_an_empty_list_carries_no_check_and_is_read_under_any_salt(
    files: tuple[Path, Path], tmp_path: Path
) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    exclusions.remove(ANNA)
    exclusions.save(path)
    assert "salt-check" not in path.read_text()
    unused = tmp_path / "never-made"
    assert len(ExclusionList.load(path, salt_file=unused)) == 0
    assert not unused.exists()


def test_a_list_from_before_the_check_is_still_read_and_gains_one(
    files: tuple[Path, Path],
) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    path.write_text("".join(f"{line}\n" for line in path.read_text().splitlines()[2:]))
    old = ExclusionList.load(path, salt_file=salt)
    assert old.excludes(ANNA)
    old.add(BEN)
    old.save(path)
    assert f"# salt-check: {old.salt_check()}" in path.read_text().splitlines()


@pytest.mark.parametrize("check", ["", "0000000000000000", "not-a-check"])
def test_a_wrong_or_damaged_check_is_refused(files: tuple[Path, Path], check: str) -> None:
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    entry = path.read_text().splitlines()[2]
    path.write_text(f"# a comment\n# salt-check: {check}\n{entry}\n")
    with pytest.raises(ValueError, match="different salt"):
        ExclusionList.load(path, salt_file=salt)
    # Two check lines, one of them right: still refused. A file that was stitched
    # together from two lists has entries under two salts.
    path.write_text(f"# salt-check: {exclusions.salt_check()}\n# salt-check: {check}\n{entry}\n")
    with pytest.raises(ValueError, match="different salt"):
        ExclusionList.load(path, salt_file=salt)


def test_entries_without_their_salt_are_an_error_not_an_empty_list(
    files: tuple[Path, Path],
) -> None:
    """If the salt file is lost, a fresh salt would match none of the entries, and the
    people on the list would be profiled again without anyone noticing."""
    path, salt = files
    exclusions = ExclusionList.load(path, salt_file=salt)
    exclusions.add(ANNA)
    exclusions.save(path)
    salt.unlink()
    with pytest.raises(ValueError, match="has entries but their salt is missing"):
        ExclusionList.load(path, salt_file=salt)
    assert not salt.exists()


@pytest.mark.parametrize("line", ["800000000000000001", "not a hash", "ABCDEF0123456789", "abc"])
def test_a_damaged_list_is_refused(files: tuple[Path, Path], line: str) -> None:
    path, salt = files
    path.parent.mkdir(parents=True)
    path.write_text(f"# comment\n\n0123456789abcdef\n{line}\n")
    with pytest.raises(ValueError, match="line 4 is not an exclusion entry"):
        ExclusionList.load(path, salt_file=salt)


def test_comments_and_blank_lines_are_fine(files: tuple[Path, Path]) -> None:
    path, salt = files
    path.parent.mkdir(parents=True)
    salt.write_text("ab" * 32 + "\n")
    path.write_text("# people who asked\n\n  0123456789abcdef  \n")
    assert len(ExclusionList.load(path, salt_file=salt)) == 1


def test_adding_needs_an_account(files: tuple[Path, Path]) -> None:
    path, salt = files
    with pytest.raises(ValueError, match="an account id is needed"):
        ExclusionList.load(path, salt_file=salt).add("  ")


def test_the_defaults_are_files_in_the_home_folder_and_tests_never_touch_them() -> None:
    # conftest points both defaults at a temporary folder for every test.
    assert privacy.DEFAULT_EXCLUSIONS_FILE.name == "profile_exclusions"
    assert privacy.DEFAULT_SALT_FILE.name == "profile_salt"
    real = Path.home() / ".ontheclock" / "profile_exclusions"
    assert real != privacy.DEFAULT_EXCLUSIONS_FILE
    exclusions = ExclusionList.load()
    assert exclusions.add(ANNA)
    exclusions.save()
    assert privacy.DEFAULT_EXCLUSIONS_FILE.exists()
    assert ExclusionList.load().excludes(ANNA)
