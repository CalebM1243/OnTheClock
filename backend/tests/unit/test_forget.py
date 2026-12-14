"""Taking a person or league out of the training corpus (security review H2)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ontheclock import cli
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.prediction import forget
from ontheclock.prediction.corpus import (
    CorpusDraft,
    UserHasher,
    read_drafts,
    shard_files,
    write_drafts,
)
from ontheclock.prediction.forget import ForgottenList, forget_corpus
from tests.conftest import FakeSleeperAPI
from tests.sleeper_graph import user_id
from tests.unit.test_corpus import make_draft
from tests.unit.test_crawler import HASH, U, _no_sleep, build_graph, crawler

ANNA, BEN = "111111111111111111", "222222222222222222"
SALT = b"0123456789abcdef-test-salt"


def corpus(tmp_path: Path, hasher: UserHasher = HASH) -> Path:
    """Three drafts: Anna's, Ben's, and one in league L9 with neither."""
    folder = tmp_path / "corpus"
    write_drafts(folder, [make_draft("a", team_managers={1: hasher(ANNA), 2: "x"})])
    write_drafts(
        folder,
        [
            make_draft("b", team_managers={1: hasher(BEN), 2: None}),
            make_draft("c", league_hash=hasher("L9"), team_managers={1: "y", 2: "z"}),
        ],
    )
    return folder


def test_a_forgotten_account_leaves_every_draft_it_was_in(tmp_path: Path) -> None:
    source = corpus(tmp_path)
    before = sorted(p.read_bytes() for p in shard_files(source))
    forgotten = ForgottenList(HASH)
    assert forgotten.add(ANNA) is True
    assert forgotten.add(f" {ANNA} ") is False
    result = forget_corpus(source, tmp_path / "new", forgotten)
    assert (result.kept, result.dropped, result.shards) == (2, 1, 2)
    assert sorted(d.draft_hash for d in read_drafts(tmp_path / "new")) == ["b", "c"]
    # The source is only read; the copy keeps its shard names.
    assert sorted(p.read_bytes() for p in shard_files(source)) == before
    assert [p.name for p in shard_files(tmp_path / "new")] == [p.name for p in shard_files(source)]


def test_a_forgotten_league_leaves_too(tmp_path: Path) -> None:
    forgotten = ForgottenList(HASH)
    forgotten.add("L9")
    forget_corpus(corpus(tmp_path), tmp_path / "new", forgotten)
    assert sorted(d.draft_hash for d in read_drafts(tmp_path / "new")) == ["a", "b"]


def test_the_copy_goes_to_a_new_folder_only(tmp_path: Path) -> None:
    source = corpus(tmp_path)
    (tmp_path / "taken").mkdir()
    with pytest.raises(ValueError, match="already exists"):
        forget_corpus(source, tmp_path / "taken", ForgottenList(HASH))
    with pytest.raises(ValueError, match="no corpus shards"):
        forget_corpus(tmp_path / "taken", tmp_path / "new", ForgottenList(HASH))


def test_the_list_holds_no_ids_and_its_salt_is_checked(tmp_path: Path) -> None:
    path = tmp_path / "forgotten"
    listed = ForgottenList.load(path, HASH)
    assert len(listed) == 0
    assert not listed.drops(make_draft("a", team_managers={1: HASH(ANNA), 2: None}))
    listed.add(ANNA)
    listed.save(path)
    text = path.read_text()
    assert ANNA not in text
    assert (path.stat().st_mode & 0o777) == 0o600
    again = ForgottenList.load(path, HASH)
    assert again.drops(make_draft("a", team_managers={1: HASH(ANNA), 2: None}))
    with pytest.raises(ValueError, match="different corpus salt"):
        ForgottenList.load(path, UserHasher(b"another-salt-0123456789"))
    path.write_text("not a hash\n")
    with pytest.raises(ValueError, match="line 1"):
        ForgottenList.load(path, HASH)


async def test_the_crawl_never_keeps_a_forgotten_accounts_drafts(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    build_graph(fake_sleeper)
    forgotten = ForgottenList(HASH)
    forgotten.add(U[3])  # in D1 and D2, not D3
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0, max_attempts=1) as client:
        kept: list[CorpusDraft] = []
        stats = await crawler(client, forgotten=forgotten.drops).run([U[0]], kept.append)
    assert [d.draft_hash for d in kept] == [str(HASH("D3"))]
    assert stats.skipped["forgotten"] == 2


def test_the_command_forgets_and_copies_without_printing_ids(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    salt = tmp_path / "salt"
    salt.write_text(SALT.hex() + "\n")
    source = corpus(tmp_path, UserHasher(SALT))
    fake_sleeper.responses["/user/anna_drafts"] = {"user_id": ANNA, "username": "anna_drafts"}
    args = ["sleeper", "forget", "anna_drafts", "--salt-file", str(salt)]
    copy = ["--corpus", str(source), "--out", str(tmp_path / "new")]
    assert cli.main([*args, *copy]) == 0
    out = capsys.readouterr().out
    assert "account added to the forgotten list (1 on it)" in out
    assert "2 drafts kept, 1 draft left out, from 2 shards" in out
    assert ANNA not in out
    assert forget.DEFAULT_FORGOTTEN_FILE.exists()
    assert ANNA not in forget.DEFAULT_FORGOTTEN_FILE.read_text()
    assert cli.main(args) == 0
    assert "already on the forgotten list" in capsys.readouterr().out
    assert cli.main(["sleeper", "forget", "L9", "--league", "--salt-file", str(salt)]) == 0
    assert "league added to the forgotten list (2 on it)" in capsys.readouterr().out


def test_the_command_refuses_before_changing_anything(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    salt = ["--salt-file", str(tmp_path / "salt")]
    with pytest.raises(SystemExit, match="go together"):
        cli.main(["sleeper", "forget", ANNA, "--is-id", "--corpus", str(tmp_path), *salt])
    (tmp_path / "out").mkdir()
    with pytest.raises(SystemExit, match="already exists"):
        cli.main(
            ["sleeper", "forget", ANNA, "--is-id", "--corpus", str(tmp_path), "--out",
             str(tmp_path / "out"), *salt]
        )  # fmt: skip
    with pytest.raises(SystemExit, match="no such user"):
        cli.main(["sleeper", "forget", "nobody_by_this_name", *salt])
    assert not forget.DEFAULT_FORGOTTEN_FILE.exists()


def test_a_crawl_with_a_damaged_list_does_not_start(
    fake_sleeper: FakeSleeperAPI, tmp_path: Path
) -> None:
    forget.DEFAULT_FORGOTTEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    forget.DEFAULT_FORGOTTEN_FILE.write_text("damaged\n")
    args = ["sleeper", "crawl", "--seed", user_id(1), "--season", "2026"]
    with pytest.raises(SystemExit, match="cannot read the forgotten list"):
        cli.main([*args, "--out", str(tmp_path / "c"), "--salt-file", str(tmp_path / "s")])
    assert not (tmp_path / "c").exists()
