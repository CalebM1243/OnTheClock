from __future__ import annotations

import gzip
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from ontheclock.news.evidence import GENESIS, EvidenceError, EvidenceStore, Record

T0 = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)


def store_of(tmp_path: Path) -> EvidenceStore:
    return EvidenceStore(tmp_path / "news")


def test_a_line_links_to_the_one_before_and_keeps_the_body(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("nflverse.trades", "https://x/a", b"one", T0)
    b = store.append("nflverse.draft_picks", "https://x/b", b"two", T0 + timedelta(hours=1))
    assert (a.seq, a.prev) == (1, GENESIS)
    assert (b.seq, b.prev) == (2, a.hash)
    assert a.status == b.status == "saved"
    assert store.load(a) == b"one"
    assert store.load(b) == b"two"
    # the body is kept gzipped under its own hash
    assert a.file == f"raw/{a.sha256[:2]}/{a.sha256}.gz"
    assert gzip.decompress((store.root / a.file).read_bytes()) == b"one"
    assert store.records() == [a, b]
    assert store.verify().problems == []


def test_an_unchanged_body_is_logged_but_not_stored_again(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"same", T0)
    b = store.append("s", "https://x", b"same", T0 + timedelta(days=1))
    c = store.append("s", "https://x", b"new", T0 + timedelta(days=2))
    d = store.append("s", "https://x", b"same", T0 + timedelta(days=3))  # back to the old one
    assert [r.status for r in (a, b, c, d)] == ["saved", "unchanged", "saved", "saved"]
    assert b.file == a.file
    assert d.file == a.file  # the same bytes are one file
    assert len(list((store.root / "raw").rglob("*.gz"))) == 2
    assert store.verify().problems == []


def test_the_same_body_from_two_sources_is_one_file_and_each_source_is_saved(
    tmp_path: Path,
) -> None:
    store = store_of(tmp_path)
    a = store.append("one", "https://x", b"same", T0)
    b = store.append("two", "https://y", b"same", T0)
    assert (a.status, b.status) == ("saved", "saved")
    assert a.file == b.file


def test_a_fetch_older_than_the_log_is_refused(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x", b"a", T0)
    with pytest.raises(EvidenceError, match="clock moved back"):
        store.append("s", "https://x", b"b", T0 - timedelta(seconds=1))
    store.append("s", "https://x", b"b", T0)  # equal is fine


def test_times_need_a_zone_and_sources_a_plain_id(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    with pytest.raises(ValueError, match="time zone"):
        store.append("s", "https://x", b"a", datetime(2027, 1, 1))  # noqa: DTZ001
    for bad in ("", "Upper", "a b", "../x", "x" * 70):
        with pytest.raises(ValueError, match="not a source id"):
            store.append(bad, "https://x", b"a", T0)


def _lines(store: EvidenceStore) -> list[str]:
    return store.log.read_text().splitlines()


def test_verify_finds_a_changed_line(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x/1", b"a", T0)
    store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    lines = _lines(store)
    edited = json.loads(lines[0])
    edited["url"] = "https://elsewhere"
    store.log.write_text("\n".join([json.dumps(edited, sort_keys=True), lines[1]]) + "\n")
    assert any("seq 1: hash does not match" in p for p in store.verify().problems)
    # an edit that also recomputes its own hash breaks the line after it
    forged = Record.build(
        seq=1,
        source="s",
        url="https://elsewhere",
        fetched_at=T0,
        sha256=edited["sha256"],
        size=edited["size"],
        status="saved",
        file=edited["file"],
        prev=GENESIS,
    )
    store.log.write_text("\n".join([forged.to_json(), lines[1]]) + "\n")
    problems = store.verify().problems
    assert not any("seq 1: hash" in p for p in problems)
    assert any("seq 2: prev does not match" in p for p in problems)


def test_verify_finds_a_removed_or_reordered_line(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    for i in range(3):
        store.append("s", f"https://x/{i}", bytes([i]), T0 + timedelta(days=i))
    lines = _lines(store)
    store.log.write_text(lines[0] + "\n" + lines[2] + "\n")
    assert any("prev does not match" in p for p in store.verify().problems)
    store.log.write_text("\n".join([lines[1], lines[0], lines[2]]) + "\n")
    assert any("seq is" in p for p in store.verify().problems)


def test_verify_finds_a_changed_or_missing_body(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"original", T0)
    path = store.root / a.file
    path.write_bytes(gzip.compress(b"tampered"))
    assert any("does not match its log line" in p for p in store.verify().problems)
    path.unlink()
    assert any("cannot be read" in p for p in store.verify().problems)


def test_a_body_path_outside_the_folder_is_refused(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"a", T0)
    outside = Record.build(
        seq=1,
        source="s",
        url="u",
        fetched_at=T0,
        sha256=a.sha256,
        size=1,
        status="saved",
        file="../elsewhere.gz",
        prev=GENESIS,
    )
    with pytest.raises(EvidenceError, match="outside the evidence folder"):
        store.load(outside)


def test_a_cut_off_last_line_is_ignored_and_cut_before_the_next(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x/1", b"a", T0)
    with store.log.open("ab") as handle:
        handle.write(b'{"seq": 2, "sourc')  # a crash in the middle of an append
    assert store.records() == [a]
    b = store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    assert b.seq == 2
    assert b.prev == a.hash
    assert store.verify().problems == []
    assert store.log.read_text().endswith("\n")


def test_a_complete_last_line_missing_only_its_newline_is_kept(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x/1", b"a", T0)
    store.log.write_text(store.log.read_text().rstrip("\n"))
    assert store.records() == [a]
    b = store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    assert [r.seq for r in store.records()] == [1, 2]
    assert b.prev == a.hash


def test_a_bad_line_in_the_middle_is_damage(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x/1", b"a", T0)
    store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    lines = _lines(store)
    store.log.write_text("garbage\n" + lines[1] + "\n")
    with pytest.raises(EvidenceError, match="bad log line"):
        store.records()
    assert store.verify().problems[0].startswith("bad log line")


@pytest.mark.parametrize(
    "change",
    [
        {"status": "weird"},
        {"sha256": "xyz"},
        {"prev": "short"},
        {"hash": "short"},
        {"source": "Bad Source"},
        {"seq": 0},
        {"size": -1},
        {"fetchedAt": "2027-01-01T00:00:00"},  # no zone
    ],
)
def test_a_malformed_line_is_refused(tmp_path: Path, change: dict[str, object]) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"a", T0)
    raw = json.loads(a.to_json()) | change
    with pytest.raises(EvidenceError):
        Record.from_json(json.dumps(raw))


def test_the_checkpoint_pins_the_head_and_is_written_once_per_head(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    empty = store.checkpoint(date(2027, 3, 1))
    assert (empty.through_seq, empty.head_hash, empty.prev) == (0, GENESIS, GENESIS)
    a = store.append("s", "https://x", b"a", T0)
    first = store.checkpoint(date(2027, 3, 1))
    assert (first.through_seq, first.head_hash, first.prev) == (1, a.hash, empty.hash)
    assert store.checkpoint(date(2027, 3, 2)) == first  # nothing new: no new line
    b = store.append("s", "https://x", b"b", T0 + timedelta(days=1))
    second = store.checkpoint(date(2027, 3, 2))
    assert (second.through_seq, second.head_hash, second.prev) == (2, b.hash, first.hash)
    assert len(store.digests()) == 3
    assert store.verify().problems == []


def test_a_checkpoint_catches_a_rewritten_log(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x/1", b"a", T0)
    store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    store.checkpoint(date(2027, 3, 2))
    # someone rewrites the log from the second line on, keeping its own chain valid
    keep = _lines(store)[0]
    store.log.write_text(keep + "\n")
    store.append("s", "https://x/2", b"different", T0 + timedelta(days=1))
    problems = store.verify().problems
    assert any("the log no longer matches it" in p for p in problems)
    # and a checkpoint line that was edited fails its own hash
    digests = json.loads(store.digests_file.read_text().splitlines()[0])
    digests["throughSeq"] = 1
    store.digests_file.write_text(json.dumps(digests) + "\n")
    assert any("hash does not match its fields" in p for p in store.verify().problems)


def test_a_chain_of_checkpoints_must_link(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x/1", b"a", T0)
    store.checkpoint(date(2027, 3, 1))
    store.append("s", "https://x/2", b"b", T0 + timedelta(days=1))
    store.checkpoint(date(2027, 3, 2))
    lines = store.digests_file.read_text().splitlines()
    store.digests_file.write_text(lines[1] + "\n")  # the first checkpoint removed
    assert any("prev does not match the digest before" in p for p in store.verify().problems)


def test_last_returns_the_newest_line_of_a_source(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    assert store.last("s") is None
    store.append("s", "https://x", b"a", T0)
    b = store.append("s", "https://x", b"b", T0 + timedelta(hours=1))
    store.append("other", "https://y", b"c", T0 + timedelta(hours=2))
    assert store.last("s") == b


def test_the_lock_stops_a_second_run(tmp_path: Path) -> None:
    from ontheclock.adapters.sleeper.snapshots import SnapshotError

    store = store_of(tmp_path)
    with store.locked(), pytest.raises(SnapshotError, match="in progress"), store.locked():
        pass


# ---------------------------------------------------------------- review of PR 449


NO_ANCHORS = "no timestamp anchors: only a checkpoint copied out proves anything"


def _three(store: EvidenceStore) -> list[Record]:
    return [
        store.append("s", f"https://x/{i}", f"body {i}".encode(), T0 + timedelta(days=i))
        for i in range(3)
    ]


def test_a_log_cut_below_a_checkpoint_is_reported_not_a_crash(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    _three(store)
    store.checkpoint(date(2027, 3, 3))
    lines = _lines(store)
    store.log.write_text("\n".join(lines[:1]) + "\n")  # lines 2 and 3 removed
    problems = store.verify().problems
    assert any("the log is shorter than it (seq 3)" in p for p in problems)


def test_a_checkpoint_with_an_impossible_seq_is_reported(tmp_path: Path) -> None:
    from ontheclock.news.evidence import Digest

    store = store_of(tmp_path)
    _three(store)
    for seq in (-9, 4):
        bad = Digest.build(date(2027, 3, 3), seq, GENESIS, GENESIS)
        store.digests_file.write_text(bad.to_json() + "\n")
        assert any("the log is shorter than it" in p for p in store.verify().problems), seq
    ok = Digest.build(date(2027, 3, 3), 3, store.records()[2].hash, GENESIS)
    store.digests_file.write_text(ok.to_json() + "\n")
    assert store.verify().problems == []
    empty = Digest.build(date(2027, 3, 3), 0, GENESIS, GENESIS)  # a checkpoint of nothing
    store.digests_file.write_text(empty.to_json() + "\n")
    assert store.verify().problems == []


def test_verify_says_what_is_missing_without_calling_it_damage(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    assert store.verify().notes == []  # an empty store has nothing to note
    _three(store)
    assert store.verify().notes == [
        "no checkpoints: nothing here proves the log was not rewritten",
        NO_ANCHORS,
    ]
    store.checkpoint(date(2027, 3, 3))
    assert store.verify().notes == [NO_ANCHORS]
    with store.log.open("ab") as handle:
        handle.write(b'{"seq": 4, "sour')
    with store.digests_file.open("ab") as handle:
        handle.write(b'{"day": "2027')
    report = store.verify()
    assert report.problems == []
    assert any("evidence.jsonl is cut off" in n for n in report.notes)
    assert any("digests.jsonl is cut off" in n for n in report.notes)


def test_a_checkpoint_copied_out_must_still_be_in_the_log(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a, b, c = _three(store)
    assert store.verify(expect=(2, b.hash)).problems == []
    assert store.verify(expect=(1, a.hash)).problems == []
    assert store.verify(expect=(3, c.hash)).problems == []
    for seq, digest in ((2, a.hash), (4, c.hash), (0, GENESIS), (-1, c.hash)):
        problems = store.verify(expect=(seq, digest)).problems
        assert any("does not hold the checkpoint" in p for p in problems), (seq, digest)
    # a rewrite that recomputes every line hash and every digest passes the chain checks,
    # and only the copy kept outside the store catches it
    forged = EvidenceStore(tmp_path / "forged")
    for i in range(3):
        forged.append("s", f"https://x/{i}", f"other {i}".encode(), T0 + timedelta(days=i))
    forged.checkpoint(date(2027, 3, 3))
    assert forged.verify().problems == []
    assert any("does not hold" in p for p in forged.verify(expect=(3, c.hash)).problems)


def test_a_line_that_is_not_exactly_what_the_store_writes_is_reported(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    _three(store)
    store.checkpoint(date(2027, 3, 3))
    original = store.log.read_text()
    lines = original.splitlines()
    extra = json.loads(lines[1]) | {"note": "added later"}
    store.log.write_text("\n".join([lines[0], json.dumps(extra, sort_keys=True), lines[2]]) + "\n")
    assert any("seq 2: the line is not exactly" in p for p in store.verify().problems)
    stringly = json.loads(lines[2]) | {"seq": "3"}
    store.log.write_text("\n".join([*lines[:2], json.dumps(stringly, sort_keys=True)]) + "\n")
    assert any("seq 3: the line is not exactly" in p for p in store.verify().problems)
    store.log.write_text(original)
    assert store.verify().problems == []
    digest = json.loads(store.digests_file.read_text())
    store.digests_file.write_text(json.dumps(digest | {"extra": 1}) + "\n")
    assert any("the line is not exactly" in p for p in store.verify().problems)


def test_recent_checks_only_the_last_bodies_but_the_whole_chain(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a, b, _ = _three(store)
    (store.root / a.file).write_bytes(gzip.compress(b"tampered"))
    assert any("seq 1" in p for p in store.verify().problems)
    assert store.verify(recent=2).problems == []  # lines 2 and 3 only
    assert any("last 2 of 3 lines only" in n for n in store.verify(recent=2).notes)
    assert any("seq 1" in p for p in store.verify(recent=3).problems)
    assert store.verify(recent=3).notes == [
        "no checkpoints: nothing here proves the log was not rewritten",
        NO_ANCHORS,
    ]
    (store.root / b.file).write_bytes(gzip.compress(b"tampered"))
    assert any("seq 2" in p for p in store.verify(recent=2).problems)  # the edge is included
    lines = _lines(store)
    store.log.write_text("\n".join([lines[0], lines[2]]) + "\n")  # the chain is always checked
    assert any("prev does not match" in p for p in store.verify(recent=1).problems)


def test_the_size_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import ontheclock.news.evidence as ev

    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"four", T0)
    monkeypatch.setattr(ev, "MAX_BODY_BYTES", 4)
    assert store.load(a) == b"four"  # exactly the limit
    monkeypatch.setattr(ev, "MAX_BODY_BYTES", 3)
    with pytest.raises(EvidenceError, match="does not match its log line"):
        store.load(a)
    size = store.log.stat().st_size
    monkeypatch.setattr(ev, "MAX_LOG_BYTES", size)
    assert store.records() == [a]  # exactly the limit
    monkeypatch.setattr(ev, "MAX_LOG_BYTES", size - 1)
    with pytest.raises(EvidenceError, match="too large to be a log"):
        store.records()


def test_a_last_line_too_long_to_be_one_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ontheclock.news.evidence as ev

    store = store_of(tmp_path)
    store.append("s", "https://x", b"a", T0)
    monkeypatch.setattr(ev, "MAX_LINE_BYTES", 40)
    with store.log.open("ab") as handle:
        handle.write(b"x" * 200)  # a long cut-off tail with no newline in the last 40 bytes
    with pytest.raises(EvidenceError, match="too long to be one"):
        store.append("s", "https://x", b"b", T0 + timedelta(days=1))


def test_the_edges_of_a_valid_line(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    a = store.append("s", "https://x", b"", T0)  # an empty body has size 0 and is fine here
    assert a.size == 0
    assert Record.from_json(a.to_json()) == a
    assert a.seq == 1
    with pytest.raises(EvidenceError):
        Record.from_json(json.dumps(json.loads(a.to_json()) | {"seq": 0}))


def test_a_damaged_digest_line_in_the_middle_is_damage(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    store.append("s", "https://x", b"a", T0)
    store.checkpoint(date(2027, 3, 1))
    store.append("s", "https://x", b"b", T0 + timedelta(days=1))
    store.checkpoint(date(2027, 3, 2))
    lines = store.digests_file.read_text().splitlines()
    store.digests_file.write_text("garbage\n" + lines[1] + "\n")
    with pytest.raises(EvidenceError, match="bad digest line"):
        store.digests()
    assert store.verify().problems[0].startswith("bad digest line")


def test_a_garbled_last_line_that_ends_in_a_newline_is_damage(tmp_path: Path) -> None:
    store = store_of(tmp_path)
    _three(store)
    store.checkpoint(date(2027, 3, 3))
    for path, read in ((store.log, store.records), (store.digests_file, store.digests)):
        original = path.read_bytes()
        path.write_bytes(
            original + b'{"seq": 4, "sour\n'
        )  # complete line, garbled: not a crash cut
        with pytest.raises(EvidenceError):
            read()
        path.write_bytes(original)
