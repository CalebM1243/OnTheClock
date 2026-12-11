from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock import cli
from tests.conftest import FakeSleeperAPI


def test_watch_prints_picks(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("mock_linear")  # complete draft: replays then exits
    assert cli.main(["sleeper", "watch", "1180000000000000202"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("[context] Mock Draft: linear draft, 8 teams x 3 rounds")
    assert out[1] == "1.01 (#1) Team 1: Ja'Marr Chase WR CIN"
    assert "3.06 (#22) Team 6: Philadelphia Eagles DEF PHI" in out
    assert len(out) == 25


def test_watch_shows_auction_prices(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_auction")
    draft_path = "/draft/1180000000000000303"
    fake_sleeper.responses[draft_path] = fake_sleeper.responses[draft_path] | {"status": "complete"}
    assert cli.main(["sleeper", "watch", "1180000000000000303"]) == 0
    assert "Auction Team 3: Ja'Marr Chase WR CIN $62" in capsys.readouterr().out


def test_context_prints_json(
    fake_sleeper: FakeSleeperAPI, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(["sleeper", "context", "1180000000000000101"]) == 0
    assert json.loads(capsys.readouterr().out)["leagueName"] == "Synthetic Keeper League"


def test_record_writes_raw_responses(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    assert cli.main(["sleeper", "record", "1180000000000000101", str(tmp_path)]) == 0
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(
        [
            "draft.json",
            "league.json",
            "picks.json",
            "rosters.json",
            "traded_picks.json",
            "users.json",
        ]
    )
    picks = json.loads((tmp_path / "picks.json").read_text())
    assert len(picks) == 30


def test_crawl_writes_a_corpus_and_resumes(
    fake_sleeper: FakeSleeperAPI,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ontheclock.prediction.corpus import read_drafts
    from tests.sleeper_graph import add_draft, list_drafts, user_id

    monkeypatch.delenv("ONTHECLOCK_CORPUS_SALT", raising=False)
    users = [user_id(n) for n in range(1, 9)]
    d1 = add_draft(fake_sleeper, "D1", users)
    list_drafts(fake_sleeper, users[0], "2026", [d1])
    fake_sleeper.responses["/user/seeduser"] = {"user_id": users[0], "username": "seeduser"}
    out = tmp_path / "corpus"
    args = [
        "sleeper", "crawl", "--seed", "seeduser", "--season", "2026", "--out", str(out),
        "--salt-file", str(tmp_path / "salt"), "--per-minute", "900", "--max-hours", "0.01",
    ]  # fmt: skip
    assert cli.main(args) == 0
    assert "1 drafts written" in capsys.readouterr().out
    assert len(list(read_drafts(out))) == 1
    assert cli.main(args) == 0
    captured = capsys.readouterr()
    assert "resuming: 1 drafts" in captured.err
    assert "0 drafts written" in captured.out
    assert len(list(read_drafts(out))) == 1
    assert len(list(out.iterdir())) == 2  # one shard per run


def test_crawl_unknown_seed(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    args = ["sleeper", "crawl", "--seed", "nobody", "--season", "2026",
            "--out", str(tmp_path / "c"), "--salt-file", str(tmp_path / "salt")]  # fmt: skip
    with pytest.raises(SystemExit, match="no user 'nobody'"):
        cli.main(args)


def test_crawl_refuses_a_file_as_output(fake_sleeper: FakeSleeperAPI, tmp_path: Path) -> None:
    fake_sleeper.responses["/user/seeduser"] = {"user_id": "1", "username": "seeduser"}
    old_file = tmp_path / "corpus.jsonl.gz"
    old_file.write_bytes(b"")
    args = ["sleeper", "crawl", "--seed", "seeduser", "--season", "2026",
            "--out", str(old_file), "--salt-file", str(tmp_path / "salt")]  # fmt: skip
    with pytest.raises(SystemExit, match="--out must be a directory"):
        cli.main(args)
