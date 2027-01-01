"""The rehearsal of the 2027 sealing (#426) on made-up values, through the command line:
seal, verify, score, a changed byte, a missing arm and a seal made after the deadline.
Stamps come from a throwaway timestamp authority; nothing real is reached."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from ontheclock.cli import main
from ontheclock.news import cli as news_cli
from ontheclock.news import evidence
from ontheclock.news import seal as seal_module
from ontheclock.news.anchor import Anchor, Authority, _children, _read, imprint_of
from ontheclock.news.collect import collect
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher
from ontheclock.news.seal import SOURCE, Manifest, SealRefusedError, seal, verify_seals
from tests.unit.news.fake_tsa import FakeTsa

CUTOFF = datetime(2027, 8, 27, 23, 0, tzinfo=UTC)
NOW = datetime(2027, 8, 28, 9, 0, tzinfo=UTC)
DEADLINE = datetime(2027, 9, 9, 0, 0, tzinfo=UTC)
URL = "https://tsa.test/tsr"
MADE_UP = {
    "sleeper": b'{"made-up one": 110.0, "made-up two": 50.0}',
    "sleeper-news": b'{"made-up one": 90.0, "made-up two": 50.0}',
}
ACTUAL = {"made-up one": 100.0, "made-up two": 56.0}


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Stamps:
    """The fake authority's service: stamps at the clock's time unless told otherwise."""

    def __init__(self, tsa: FakeTsa, clock: Clock) -> None:
        self.tsa, self.clock = tsa, clock
        self.down = False
        self.router: respx.Router | None = None
        self.late = timedelta(0)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503)
        _, body, _ = _read(request.content, 0)
        fields = _children(body)
        imprint = _children(fields[1][1])[1][1]
        nonce = int.from_bytes(fields[2][1], "big")
        answer = self.tsa.answer(imprint, nonce, self.clock.now + self.late)
        return httpx.Response(200, content=answer)


@pytest.fixture(scope="module")
def tsa() -> FakeTsa:
    return FakeTsa()


@pytest.fixture
def authority(tsa: FakeTsa) -> Authority:
    return Authority("test", URL, "made up", date(2026, 1, 1), tsa.root_sha256, tsa.root_pem)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(news_cli, "_now", clock)
    return clock


@pytest.fixture
def stamps(
    monkeypatch: pytest.MonkeyPatch, tsa: FakeTsa, clock: Clock, authority: Authority
) -> Iterator[Stamps]:
    monkeypatch.setattr(news_cli, "AUTHORITIES", (authority,))
    monkeypatch.setattr(evidence, "AUTHORITIES", (authority,))
    service = Stamps(tsa, clock)
    with respx.mock(assert_all_called=False) as router:
        router.post(URL).mock(side_effect=service)
        service.router = router
        yield service


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    out = {name: tmp_path / f"{name}.json" for name in MADE_UP}
    for name, path in out.items():
        path.write_bytes(MADE_UP[name])
    return out


def _seal_args(
    out: Path, files: dict[str, Path], *, require: tuple[str, ...] = tuple(MADE_UP)
) -> list[str]:
    args = ["news", "seal", "--out", str(out), "--cutoff", CUTOFF.isoformat()]
    args += ["--deadline", DEADLINE.isoformat(), "--require", *require]
    for name, path in files.items():
        args += ["--arm", f"{name}={path}"]
    return args


def _pair(cutoff: datetime, deadline: datetime = DEADLINE) -> tuple[str, str]:
    return "--protocol", f"{cutoff.isoformat()}={deadline.isoformat()}"


PROTOCOL = _pair(CUTOFF)


def _verify(out: Path, *more: str, protocol: tuple[str, ...] = PROTOCOL) -> int:
    return main(["news", "seal", "--verify", "--out", str(out), *protocol, *more])


def _score(out: Path) -> dict[str, float]:
    """Mean squared error per arm, paired by player, from the sealed copies, and only
    once ``--verify`` has accepted them. The real measure comes with the protocol."""
    if _verify(out, "--require", *MADE_UP) != 0:
        raise ValueError("the seal did not verify: nothing is scored")
    manifest = _manifest(out)
    folder = out / manifest.folder()
    arms = {a.name: json.loads((folder / a.name).read_bytes()) for a in manifest.arms}
    players = sorted(set(ACTUAL).intersection(*arms.values()))
    return {
        name: sum((values[p] - ACTUAL[p]) ** 2 for p in players) / len(players)
        for name, values in arms.items()
    }


def _manifest(out: Path) -> Manifest:
    store = EvidenceStore(out)
    return Manifest.parse(store.load(store.records()[-1]))


@pytest.fixture
def sealed(tmp_path: Path, files: dict[str, Path], stamps: Stamps) -> Path:
    out = tmp_path / "news"
    assert main(_seal_args(out, files)) == 0
    return out


def test_rehearsal_seal_then_verify(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    clock: Clock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sealed = tmp_path / "news"
    support = tmp_path / "effects.json"
    support.write_bytes(b'{"made-up effect": 1}')
    assert main([*_seal_args(sealed, files), "--support", f"effects={support}"]) == 0
    text = capsys.readouterr().out
    record = EvidenceStore(sealed).records()[-1]
    manifest = _manifest(sealed)
    block = text.split("commit this block:\n")[1]
    assert f"log {record.seq}:{record.hash}" in block
    assert [a.name for a in manifest.arms] == ["sleeper", "sleeper-news"]
    for entry in manifest.files:
        assert f"{entry.role} {entry.name} sha256:{entry.sha256} bytes:{entry.size}" in block
    assert (manifest.files[0].name, manifest.files[0].role) == ("effects", "support")
    assert f"deadline {DEADLINE.isoformat()}" in block
    # digests only: no forecast value in the printed block or the log's manifest
    assert "made-up player" not in text
    assert b"made-up player" not in EvidenceStore(sealed).load(record)
    clock.now = DEADLINE + timedelta(days=150)  # scored after the season
    assert _verify(sealed, "--require", *MADE_UP, "--expect", f"1:{record.hash}") == 0
    assert capsys.readouterr().out.strip().endswith("ok")
    assert _score(sealed) == {"sleeper": 68.0, "sleeper-news": 68.0}


def test_rehearsal_a_changed_byte_is_caught(
    sealed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = sealed / _manifest(sealed).folder() / "sleeper"
    body = bytearray(copy.read_bytes())
    body[-3] ^= 1
    copy.write_bytes(bytes(body))
    assert _verify(sealed) == 1
    assert "sleeper: the file was changed after it was sealed" in capsys.readouterr().out
    with pytest.raises(ValueError, match="nothing is scored"):
        _score(sealed)


def test_a_removed_or_added_file_is_caught(
    sealed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = sealed / _manifest(sealed).folder()
    (folder / "sleeper").unlink()
    (folder / "better").write_bytes(b"{}")
    assert _verify(sealed) == 1
    text = capsys.readouterr().out
    assert "sleeper: cannot read" in text
    assert "better: a file the seal does not name" in text


@pytest.mark.parametrize(
    ("given", "require", "message"),
    [
        (("sleeper",), tuple(MADE_UP), "missing arm(s): sleeper-news"),
        (tuple(MADE_UP), ("sleeper",), "unexpected arm(s): sleeper-news"),
    ],
)
def test_rehearsal_a_missing_or_extra_arm_is_refused_and_nothing_is_written(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    capsys: pytest.CaptureFixture[str],
    given: tuple[str, ...],
    require: tuple[str, ...],
    message: str,
) -> None:
    out = tmp_path / "news"
    assert main(_seal_args(out, {n: files[n] for n in given}, require=require)) == 1
    assert message in capsys.readouterr().err
    assert not (out / "seals").exists()
    assert not EvidenceStore(out).records()


def test_verify_reports_an_arm_the_seal_lacks(
    sealed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _verify(sealed, "--require", "sleeper", "blend") == 1
    assert "missing arm(s): blend" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("when", "message"),
    [
        (CUTOFF - timedelta(seconds=1), "has not passed"),
        (DEADLINE + timedelta(seconds=1), "deadline (2027-09-09T00:00:00+00:00) has passed"),
    ],
)
def test_rehearsal_a_seal_outside_cutoff_to_deadline_is_refused(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    clock: Clock,
    capsys: pytest.CaptureFixture[str],
    when: datetime,
    message: str,
) -> None:
    clock.now = when
    out = tmp_path / "news"
    assert main(_seal_args(out, files)) == 1
    assert message in capsys.readouterr().err
    assert not (out / "seals").exists()
    assert not EvidenceStore(out).records()


@pytest.mark.parametrize("when", [CUTOFF, DEADLINE])
def test_the_cutoff_and_the_deadline_themselves_are_in_time(
    tmp_path: Path, files: dict[str, Path], stamps: Stamps, clock: Clock, when: datetime
) -> None:
    clock.now = when
    assert main(_seal_args(tmp_path / "news", files)) == 0


@pytest.mark.parametrize("how", ["down", "late"])
def test_a_seal_without_a_stamp_by_the_deadline_is_not_proven(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    clock: Clock,
    capsys: pytest.CaptureFixture[str],
    how: str,
) -> None:
    out = tmp_path / "news"
    stamps.down = how == "down"
    if how == "late":
        stamps.late = DEADLINE - NOW + timedelta(hours=1)
    assert main(_seal_args(out, files)) == 2
    captured = capsys.readouterr()
    assert "commit this block:" in captured.out  # the seal is kept
    assert "NOT PROVEN" in captured.err
    clock.now = DEADLINE + timedelta(days=1)
    assert _verify(out) == 2
    text = capsys.readouterr().out
    assert "no signature-checked timestamp by its deadline" in text
    assert text.strip().endswith("NOT PROVEN")
    with pytest.raises(ValueError, match="nothing is scored"):
        _score(out)


def test_a_later_stamp_of_the_log_by_the_deadline_covers_the_seal(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trades = "trade_id,season,trade_date,gave,received\n1,2027,2027-03-01,KC,DEN\n"
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=trades))
    monkeypatch.setattr(
        news_cli, "Fetcher", lambda: Fetcher(client=httpx.Client(transport=transport))
    )
    out = tmp_path / "news"
    stamps.down = True
    assert main(_seal_args(out, files)) == 2
    stamps.down = False
    clock.now = NOW + timedelta(hours=1)
    assert main(["news", "collect", "--out", str(out), "--sources", "nflverse.trades"]) == 0
    store = EvidenceStore(out)
    assert [a.seq for a in store.anchors()[0]][-1] >= 2
    assert _verify(out) == 0


def test_a_deadline_belongs_to_its_own_cutoff(
    sealed: Path, files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    other = CUTOFF - timedelta(days=30)
    later = DEADLINE + timedelta(days=1)
    args = _swap(_swap(_seal_args(sealed, files), CUTOFF, other), DEADLINE, later)
    assert main(args) == 0
    assert _verify(sealed, *_pair(other, later)) == 0
    capsys.readouterr()
    # the two deadlines swapped between the cutoffs
    assert _verify(sealed, *_pair(other), protocol=_pair(CUTOFF, later)) == 1
    assert capsys.readouterr().out.count("is not the protocol's") == 2


def test_a_cutoff_is_sealed_once(
    sealed: Path,
    files: dict[str, Path],
    clock: Clock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock.now = NOW + timedelta(hours=1)
    assert main(_seal_args(sealed, files)) == 1  # the same files too
    assert "already sealed (seq 1)" in capsys.readouterr().err
    assert len(EvidenceStore(sealed).records()) == 1


def _swap(args: list[str], old: datetime, new: datetime) -> list[str]:
    return [new.isoformat() if a == old.isoformat() else a for a in args]


def test_a_second_cutoff_the_protocol_does_not_name_is_a_problem(
    sealed: Path, files: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    other = CUTOFF + timedelta(seconds=1)
    assert main(_swap(_seal_args(sealed, files), CUTOFF, other)) == 0
    capsys.readouterr()
    assert _verify(sealed) == 1  # never skipped
    assert f"seq 2: its cutoff {other.isoformat()} is not one of" in capsys.readouterr().out
    assert _verify(sealed, *_pair(other)) == 0  # both named


def test_a_cutoff_the_protocol_names_must_be_sealed(
    sealed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = CUTOFF - timedelta(days=30)
    assert _verify(sealed, *_pair(missing)) == 1
    assert f"the cutoff {missing.isoformat()} is not sealed" in capsys.readouterr().out


def test_a_deadline_the_sealer_made_up_does_not_pass(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    clock: Clock,
    authority: Authority,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "news"
    clock.now = DEADLINE + timedelta(days=11)  # too late for the protocol
    typed = datetime(2030, 1, 1, tzinfo=UTC)
    assert main(_swap(_seal_args(out, files), DEADLINE, typed)) == 0
    capsys.readouterr()
    assert _verify(out) == 1
    text = capsys.readouterr().out
    assert "its deadline 2030-01-01T00:00:00+00:00 is not the protocol's" in text
    # and the stamp is held to the protocol's deadline, not the typed one
    report = verify_seals(
        EvidenceStore(out), protocol={CUTOFF: DEADLINE}, now=clock.now,
        authorities=(authority,),
    )  # fmt: skip
    assert report.unproven == [f"seal at seq 1: {NO_STAMP}"]


def test_without_the_protocols_times_nothing_is_proven(
    sealed: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _verify(sealed, protocol=()) == 2
    assert "not checked against the protocol" in capsys.readouterr().out


def test_the_protocols_times_may_be_in_another_zone(sealed: Path) -> None:
    zone = timezone(timedelta(hours=-5))
    given = _pair(CUTOFF.astimezone(zone), DEADLINE.astimezone(zone))
    assert _verify(sealed, protocol=given) == 0


def test_a_file_over_the_size_limit_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(seal_module, "MAX_ARM_BYTES", 4)
    store = EvidenceStore(tmp_path / "news")
    path = tmp_path / "a"
    path.write_bytes(b"12345")
    with pytest.raises(SealRefusedError, match="too large"):
        seal(store, {"a": path}, ["a"], CUTOFF, DEADLINE, Clock())
    assert not store.records()
    path.write_bytes(b"1234")  # the limit itself fits
    assert seal(store, {"a": path}, ["a"], CUTOFF, DEADLINE, Clock()).record.seq == 1


def test_the_deadline_may_be_the_cutoff(tmp_path: Path, files: dict[str, Path]) -> None:
    clock = Clock()
    clock.now = CUTOFF
    store = EvidenceStore(tmp_path / "news")
    assert seal(store, files, list(files), CUTOFF, CUTOFF, clock).record.seq == 1


@pytest.mark.parametrize("sealed_at", [CUTOFF, DEADLINE])
def test_verify_takes_a_seal_made_at_either_end(tmp_path: Path, sealed_at: datetime) -> None:
    store = EvidenceStore(tmp_path / "news")
    store.append(SOURCE, "seal:made-up", _manifest_body(sealed_at), sealed_at)
    assert verify_seals(store, now=DEADLINE).problems == []


def test_stamps_that_cannot_be_read_leave_the_seal_unproven(
    sealed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object) -> bool:
        raise OSError("disk")

    monkeypatch.setattr(seal_module, "_stamped_by", broken)
    report = verify_seals(EvidenceStore(sealed), protocol={CUTOFF: DEADLINE}, now=NOW)
    assert report.unproven == [f"seal at seq 1: {NO_STAMP}"]


def test_a_failure_after_the_seal_is_logged_says_so(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def broken(*args: object) -> None:
        raise OSError("disk")

    monkeypatch.setattr(seal_module, "collect", broken)
    out = tmp_path / "news"
    assert main(_seal_args(out, files)) == 1
    error = capsys.readouterr().err
    assert "the seal IS in the log (seq 1: do not seal again)" in error
    assert "news collect" in error
    assert len(EvidenceStore(out).records()) == 1


def test_the_callers_fetcher_is_the_one_used(
    tmp_path: Path, files: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    used: list[object] = []
    real = collect

    def spy(store: EvidenceStore, fetcher: Fetcher, *rest: Any) -> Any:
        used.append(fetcher)
        return real(store, fetcher, *rest)

    monkeypatch.setattr(seal_module, "collect", spy)
    fetcher = Fetcher()
    seal(
        EvidenceStore(tmp_path / "news"), files, list(files), CUTOFF, DEADLINE, Clock(),
        fetcher=fetcher,
    )  # fmt: skip
    assert used == [fetcher]


def test_without_authorities_the_logs_own_pins_still_check_stamps(
    tmp_path: Path, files: dict[str, Path], stamps: Stamps, authority: Authority
) -> None:
    out = tmp_path / "news"
    stamps.down = True
    assert main(_seal_args(out, files)) == 2
    store = EvidenceStore(out)
    _stamp(store, FakeTsa(name="Someone"), 1, store.records()[0].hash)
    problems = verify_seals(store, now=NOW).problems
    assert any(p.startswith("anchor test for seq 1") for p in problems)


def test_a_rewritten_log_line_is_caught(sealed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = sealed / "evidence.jsonl"
    line = json.loads(log.read_text())
    line["url"] = "seal:2028-01-01T00:00:00+00:00"
    log.write_text(json.dumps(line, sort_keys=True) + "\n")
    assert _verify(sealed) == 1
    assert "hash does not match" in capsys.readouterr().out


def test_bad_files_are_refused(tmp_path: Path, files: dict[str, Path]) -> None:
    store = EvidenceStore(tmp_path / "news")
    empty = tmp_path / "empty"
    empty.write_bytes(b"")
    good = files["sleeper"]
    cases: list[tuple[dict[str, Path], list[str], dict[str, Path], str]] = [
        ({"../x": good}, ["../x"], {}, "not a name"),
        ({"a_b": good}, ["a_b"], {}, "not a name"),
        ({"a": good}, ["a"], {"a": good}, "both an arm and a support"),
        ({}, [], {}, "name the arms"),
        ({"a": empty}, ["a"], {}, "is empty"),
        ({"a": good}, ["a"], {"p": tmp_path / "absent"}, "cannot read"),
    ]
    for arms, require, support, message in cases:
        with pytest.raises(SealRefusedError, match=message):
            seal(store, arms, require, CUTOFF, DEADLINE, Clock(), support=support)
    with pytest.raises(SealRefusedError, match="time zone"):
        seal(store, files, list(files), CUTOFF.replace(tzinfo=None), DEADLINE, Clock())
    with pytest.raises(SealRefusedError, match="before the cutoff"):
        seal(store, files, list(files), DEADLINE, CUTOFF, Clock())
    assert verify_seals(store).problems == ["no seal found"]


def test_command_line_mistakes(
    tmp_path: Path, files: dict[str, Path], capsys: pytest.CaptureFixture[str], clock: Clock
) -> None:
    base = ["news", "seal", "--out", str(tmp_path / "news")]
    arm = f"sleeper={files['sleeper']}"
    times = ["--cutoff", CUTOFF.isoformat(), "--deadline", DEADLINE.isoformat()]
    for more, message in [
        (["--require", "sleeper", "--arm", arm], "give the --cutoff"),
        ([*times[:2], "--arm", arm], "give the --cutoff"),
        ([*times, *PROTOCOL], "go with --verify"),
        (["--verify", *times[:2]], "takes --protocol"),
        (["--verify", *PROTOCOL, *PROTOCOL], "given twice"),
        ([*times, "--arm", arm, "--support", arm], "given twice"),
        ([*times, "--expect", f"1:{'a' * 64}"], "go with --verify"),
        (["--verify", "--arm", arm], "takes --protocol"),
    ]:
        assert main([*base, *more]) == 1
        assert message in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([*base, "--arm", "no-equals-sign"])


def _stamp(store: EvidenceStore, tsa: FakeTsa, seq: int, head: str) -> None:
    """Keep a stamp dated NOW for line ``seq``, saying its hash is ``head``."""
    answer = tsa.answer(imprint_of(seq, head), 1, NOW)
    file = f"anchors/{seq}-test.tsr"
    digest = hashlib.sha256(answer).hexdigest()
    store.add_anchor(Anchor(seq, head, "test", NOW, file, digest), answer)


NO_STAMP = "no signature-checked timestamp by its deadline"


@pytest.mark.parametrize("how", ["earlier line", "another head", "another signer"])
def test_a_stamp_that_does_not_cover_the_seal_is_not_one(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    tsa: FakeTsa,
    authority: Authority,
    how: str,
) -> None:
    store = EvidenceStore(tmp_path / "news")
    first = store.append("other", "https://example.test", b"earlier", NOW)
    stamps.down = True
    done = seal(store, files, list(files), CUTOFF, DEADLINE, Clock(), authorities=(authority,))
    assert not done.stamped
    if how == "earlier line":
        _stamp(store, tsa, 1, first.hash)
    elif how == "another head":
        _stamp(store, tsa, 2, first.hash)
    else:
        _stamp(store, FakeTsa(name="Someone"), 2, done.record.hash)
    report = verify_seals(store, authorities=(authority,), now=NOW)
    assert f"seal at seq 2: {NO_STAMP}" in report.unproven


def _manifest_body(sealed_at: datetime) -> bytes:
    return Manifest(CUTOFF, DEADLINE, sealed_at, ()).body()


BETWEEN = "it was not made between its cutoff and its deadline"


@pytest.mark.parametrize(
    ("sealed_at", "logged_at", "pretty", "message"),
    [
        (CUTOFF - timedelta(hours=1),) * 2 + (False, BETWEEN),
        (DEADLINE + timedelta(hours=1),) * 2 + (False, BETWEEN),
        (NOW, NOW + timedelta(hours=1), False, "its time is not the time on its log line"),
        (NOW, NOW, True, "not a seal manifest"),
    ],
)
def test_a_manifest_put_into_the_log_by_hand_is_checked(
    tmp_path: Path, sealed_at: datetime, logged_at: datetime, pretty: bool, message: str
) -> None:
    store = EvidenceStore(tmp_path / "news")
    body = _manifest_body(sealed_at)
    if pretty:  # the same content, not as the seal writes it
        body = json.dumps(json.loads(body), indent=2).encode()
    store.append(SOURCE, "seal:made-up", body, logged_at)
    problems = verify_seals(store, now=DEADLINE + timedelta(days=1)).problems
    assert f"seal at seq 1: {message}" in problems


def test_a_second_seal_of_a_cutoff_in_the_log_is_reported(tmp_path: Path) -> None:
    store = EvidenceStore(tmp_path / "news")
    for hours in (0, 1):
        when = NOW + timedelta(hours=hours)
        store.append(SOURCE, "seal:made-up", _manifest_body(when), when)
    problems = verify_seals(store, now=DEADLINE).problems
    assert "seal at seq 2: its cutoff was already sealed at seq 1" in problems


def test_one_service_timing_out_still_leaves_a_good_seal(
    tmp_path: Path,
    files: dict[str, Path],
    stamps: Stamps,
    authority: Authority,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    slow = Authority(
        "slow", "http://slow.test", "made up", date(2026, 1, 1), authority.root_sha256,
        authority.root_pem,
    )  # fmt: skip
    both = (slow, authority)
    monkeypatch.setattr(news_cli, "AUTHORITIES", both)
    monkeypatch.setattr(evidence, "AUTHORITIES", both)
    assert stamps.router is not None
    stamps.router.post("http://slow.test").mock(side_effect=httpx.ConnectTimeout("slow"))
    out = tmp_path / "news"
    assert main(_seal_args(out, files)) == 0
    text = capsys.readouterr().out
    assert "anchor slow: failed (ConnectTimeout)" in text
    assert "anchor test: stamped" in text
    assert "signature checked" in text
    assert _verify(out, "--require", *MADE_UP) == 0
