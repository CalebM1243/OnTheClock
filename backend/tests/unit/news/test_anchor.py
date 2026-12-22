from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from ontheclock.news import anchor
from ontheclock.news.anchor import (
    Anchor,
    AnchorError,
    _integer,
    _tlv,
    build_request,
    check_answer,
    imprint_of,
    message_for,
    parse_answer,
    request_stamp,
)
from ontheclock.news.collect import Run, collect
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.fetch import Fetcher
from tests.unit.news.real_answer import REAL

HEAD = "ab" * 32
WHEN = datetime(2027, 3, 1, 9, 30, 15, tzinfo=UTC)
SHA256 = bytes.fromhex("0609608648016503040201")
NONCE = 2**62 + 12345


def fake_answer(
    imprint: bytes, nonce: int | None, when: str = "20270301093015Z", status: int = 0
) -> bytes:
    """The shape of a real answer (RFC 3161), unsigned: enough to read."""
    info = _tlv(0x02, b"\x01") + _tlv(0x06, b"\x2a\x03\x04\x01")
    info += _tlv(0x30, _tlv(0x30, SHA256 + b"\x05\x00") + _tlv(0x04, imprint))
    info += _tlv(0x02, b"\x07") + _tlv(0x18, when.encode())
    if nonce is not None:
        info += _tlv(0x02, _integer(nonce))
    signed = (
        _tlv(0x02, b"\x03")
        + _tlv(0x31, b"")
        + _tlv(0x30, _tlv(0x06, b"\x2a\x03") + _tlv(0xA0, _tlv(0x04, _tlv(0x30, info))))
    )
    token = _tlv(0x30, _tlv(0x06, b"\x2a\x02") + _tlv(0xA0, _tlv(0x30, signed)))
    return _tlv(0x30, _tlv(0x30, _tlv(0x02, bytes([status]))) + token)


def test_the_request_has_the_digest_and_a_minimal_nonce() -> None:
    imprint = imprint_of(5, HEAD)
    assert imprint == hashlib.sha256(f"5:{HEAD}".encode()).digest()
    assert message_for(5, HEAD) == f"5:{HEAD}".encode()
    request = build_request(imprint, NONCE)
    assert request[0] == 0x30
    assert SHA256 in request
    assert imprint in request
    assert request.endswith(_tlv(0x01, b"\xff"))  # ask for the authority's certificates
    assert _tlv(0x02, _integer(NONCE)) in request
    with pytest.raises(AnchorError):
        build_request(b"short", 1)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(0, "00"), (1, "01"), (127, "7f"), (128, "0080"), (255, "00ff"), (256, "0100")],
)
def test_integers_are_the_shortest_der(value: int, expected: str) -> None:
    assert _integer(value).hex() == expected
    assert int.from_bytes(_integer(value), "big", signed=True) == value
    with pytest.raises(AnchorError):
        _integer(-1)


def test_long_lengths_round_trip() -> None:
    for size in (0, 127, 128, 255, 256, 70_000):
        element = _tlv(0x04, b"x" * size)
        tag, content, end = anchor._read(element, 0)
        assert (tag, len(content), end) == (0x04, size, len(element))


def test_a_real_answer_is_read() -> None:
    stamp = check_answer(REAL, imprint_of(5, HEAD), NONCE)
    assert stamp.gen_time == datetime(2026, 12, 22, 5, 5, 5, tzinfo=UTC)
    assert stamp.nonce == NONCE
    assert stamp.imprint == imprint_of(5, HEAD)
    with pytest.raises(AnchorError, match="different digest"):
        check_answer(REAL, imprint_of(6, HEAD))
    with pytest.raises(AnchorError, match="nonce"):
        check_answer(REAL, imprint_of(5, HEAD), NONCE + 1)


def test_an_answer_is_read_and_checked() -> None:
    imprint = imprint_of(3, HEAD)
    stamp = parse_answer(fake_answer(imprint, 99))
    assert (stamp.imprint, stamp.gen_time, stamp.nonce) == (imprint, WHEN, 99)
    assert parse_answer(fake_answer(imprint, None)).nonce is None
    assert parse_answer(fake_answer(imprint, 1, "20270301093015.250Z")).gen_time == WHEN
    assert parse_answer(fake_answer(imprint, 1, status=1)).imprint == imprint  # modified
    for status in (2, 3, 4, 5):
        with pytest.raises(AnchorError, match="refused"):
            parse_answer(fake_answer(imprint, 1, status=status))
    with pytest.raises(AnchorError, match="readable time"):
        parse_answer(fake_answer(imprint, 1, "not a time"))
    other = imprint_of(4, HEAD)
    with pytest.raises(AnchorError, match="different digest"):
        check_answer(fake_answer(other, 1), imprint)


@pytest.mark.parametrize(
    "garbage", [b"", b"\x30", b"\x30\x05abc", b"hello", b"\x30\x80\x00", b"\x30\x00"]
)
def test_garbage_is_refused_not_crashed_on(garbage: bytes) -> None:
    with pytest.raises(AnchorError):
        parse_answer(garbage)


def test_every_cut_of_a_real_answer_is_refused() -> None:
    for end in range(0, len(REAL) - 1, 37):
        with pytest.raises(AnchorError):
            parse_answer(REAL[:end])


Handler = Callable[[httpx.Request], httpx.Response]


def client_for(handler: Handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_request_stamp_sends_a_query_and_checks_the_nonce() -> None:
    imprint = imprint_of(3, HEAD)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        nonce = _nonce_in(request.content)
        return httpx.Response(200, content=fake_answer(imprint, nonce))

    answer, stamp = request_stamp("https://tsa.example/tsr", imprint, client_for(handler))
    assert stamp.imprint == imprint
    assert answer == fake_answer(imprint, stamp.nonce)
    assert seen[0].headers["content-type"] == "application/timestamp-query"
    assert seen[0].method == "POST"


def _nonce_in(query: bytes) -> int:
    _, content, _ = anchor._read(query, 0)
    items = anchor._children(content)
    return int.from_bytes(items[2][1], "big")


def test_request_stamp_refuses_bad_answers() -> None:
    imprint = imprint_of(3, HEAD)
    cases = {
        "replayed nonce": lambda r: httpx.Response(200, content=fake_answer(imprint, 7)),
        "wrong digest": lambda r: httpx.Response(
            200, content=fake_answer(imprint_of(9, HEAD), _nonce_in(r.content))
        ),
        "HTTP 500": lambda r: httpx.Response(500, content=b"x"),
        "empty": lambda r: httpx.Response(200, content=b""),
        "too large": lambda r: httpx.Response(200, content=b"x" * (anchor.MAX_ANSWER_BYTES + 1)),
        "redirect": lambda r: httpx.Response(302, headers={"location": "https://evil.example"}),
    }
    for name, handler in cases.items():
        with pytest.raises(AnchorError):
            request_stamp("https://tsa.example/tsr", imprint, client_for(handler))
        assert name

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    with pytest.raises(AnchorError, match="ConnectError"):
        request_stamp("https://tsa.example/tsr", imprint, client_for(boom))
    with pytest.raises(AnchorError, match="https"):
        request_stamp("http://tsa.example/tsr", imprint, client_for(boom))


def test_the_default_authorities_are_free_and_https() -> None:
    assert set(anchor.AUTHORITIES) == {"digicert", "freetsa"}
    assert all(url.startswith("https://") for url in anchor.AUTHORITIES.values())


def test_an_anchor_line_round_trips_and_rejects_anything_else() -> None:
    line = Anchor(5, HEAD, "x", WHEN, "anchors/5-x.tsr", "c" * 64).to_json()
    assert Anchor.from_json(line).gen_time == WHEN
    assert Anchor.from_json(line).to_json() == line
    import json

    raw = json.loads(line)
    for bad in (
        raw | {"extra": 1},
        raw | {"seq": "5"},
        raw | {"seq": 0},
        raw | {"genTime": "yesterday"},
        raw | {"head": 4},
        {k: v for k, v in raw.items() if k != "head"},
    ):
        with pytest.raises(AnchorError):
            Anchor.from_json(json.dumps(bad))
    for text in ("", "nope", "[]", "5"):
        with pytest.raises(AnchorError):
            Anchor.from_json(text)


# --------------------------------------------------------- the store and the run


def authority_handler(requests: list[str], fail: frozenset[str] = frozenset()) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.host)
        if request.url.host in fail:
            return httpx.Response(503)
        _, content, _ = anchor._read(request.content, 0)
        items = anchor._children(content)
        imprint = anchor._children(items[1][1])[1][1]
        return httpx.Response(200, content=fake_answer(imprint, int.from_bytes(items[2][1], "big")))

    return handler


AUTH = {"a": "https://a.example/tsr", "b": "https://b.example/tsr"}
T0 = datetime(2027, 3, 1, 9, 0, tzinfo=UTC)


def filled(root: Path) -> EvidenceStore:
    store = EvidenceStore(root)
    for i in range(3):
        store.append("s", f"https://x/{i}", f"body {i}".encode(), T0 + timedelta(days=i))
    store.checkpoint(date(2027, 3, 3))
    return store


def run_collect(store: EvidenceStore, handler: Handler, authorities: dict[str, str] = AUTH) -> Run:
    return collect(
        store,
        Fetcher(),
        [],
        [2027],
        lambda: T0 + timedelta(days=3),
        authorities,
        client_for(handler),
    )


def test_a_run_stamps_the_head_with_every_authority_once(tmp_path: Path) -> None:
    store = filled(tmp_path)
    seen: list[str] = []
    run = run_collect(store, authority_handler(seen))
    assert seen == ["a.example", "b.example"]
    assert run.anchors == [
        "anchor a: stamped seq 3 at 2027-03-01 09:30 UTC",
        "anchor b: stamped seq 3 at 2027-03-01 09:30 UTC",
    ]
    anchors, cut = store.anchors()
    assert not cut
    assert [(a.seq, a.authority, a.file) for a in anchors] == [
        (3, "a", "anchors/3-a.tsr"),
        (3, "b", "anchors/3-b.tsr"),
    ]
    assert (tmp_path / "anchors/3-a.tsr").read_bytes()
    report = store.verify()
    assert report.problems == []
    assert any("2 timestamp anchor(s); latest covers seq 3" in n for n in report.notes)
    # the same head is not stamped twice
    again = run_collect(store, authority_handler(seen))
    assert again.anchors == ["anchor a: already stamped seq 3", "anchor b: already stamped seq 3"]
    assert seen == ["a.example", "b.example"]
    assert len(store.anchors()[0]) == 2


def test_one_authority_failing_does_not_stop_the_other_or_the_run(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run = run_collect(store, authority_handler([], fail=frozenset({"a.example"})))
    assert run.anchors[0] == "anchor a: failed (HTTP 503)"
    assert run.anchors[1].startswith("anchor b: stamped")
    assert [a.authority for a in store.anchors()[0]] == ["b"]
    assert not (tmp_path / "anchors/3-a.tsr").exists()
    # next run: the missing one is tried again, the stamped one is not
    later = run_collect(store, authority_handler([]))
    assert later.anchors[0].startswith("anchor a: stamped")
    assert later.anchors[1] == "anchor b: already stamped seq 3"


def test_a_new_head_is_stamped_again_and_an_empty_log_is_not(tmp_path: Path) -> None:
    empty = EvidenceStore(tmp_path / "empty")
    seen: list[str] = []
    assert run_collect(empty, authority_handler(seen)).anchors == []
    assert seen == []
    store = filled(tmp_path / "s")
    run_collect(store, authority_handler(seen))
    store.append("s", "https://x/4", b"more", T0 + timedelta(days=4))
    run_collect(store, authority_handler(seen))
    assert sorted((a.seq, a.authority) for a in store.anchors()[0]) == [
        (3, "a"), (3, "b"), (4, "a"), (4, "b"),
    ]  # fmt: skip
    assert store.verify().problems == []


def test_no_authorities_means_no_requests_and_a_note(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run = run_collect(store, authority_handler([]), authorities={})
    assert run.anchors == []
    assert store.verify().notes == [
        "no timestamp anchors: only a checkpoint copied out proves anything"
    ]


def test_verify_catches_every_way_an_anchor_can_be_wrong(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, authority_handler([]), authorities={"a": AUTH["a"]})
    tsr = tmp_path / "anchors/3-a.tsr"
    good = tsr.read_bytes()
    line = (tmp_path / "anchors.jsonl").read_text()

    def problems() -> list[str]:
        return store.verify().problems

    assert problems() == []
    tsr.write_bytes(good + b"\x00")
    assert any("signed answer was changed" in p for p in problems())
    tsr.write_bytes(fake_answer(imprint_of(3, "cd" * 32), 1))  # another digest, own sha on line
    anchors = store.anchors()[0][0]
    swapped = Anchor(3, HEAD, "a", WHEN, anchors.file, hashlib.sha256(tsr.read_bytes()).hexdigest())
    (tmp_path / "anchors.jsonl").write_text(swapped.to_json() + "\n")
    assert any("the log no longer holds that line" in p for p in problems())
    right = Anchor(3, store.records()[2].hash, "a", WHEN, anchors.file, swapped.sha256)
    (tmp_path / "anchors.jsonl").write_text(right.to_json() + "\n")
    assert any("different digest" in p for p in problems())
    tsr.write_bytes(good)
    (tmp_path / "anchors.jsonl").write_text(line)
    assert problems() == []
    tsr.unlink()
    assert any("signed answer is missing" in p for p in problems())
    tsr.write_bytes(good)
    wrong_time = Anchor(
        3, anchors.head, "a", WHEN + timedelta(days=1), anchors.file, anchors.sha256
    )
    (tmp_path / "anchors.jsonl").write_text(wrong_time.to_json() + "\n")
    assert any("time on the line" in p for p in problems())
    wrong_file = Anchor(3, anchors.head, "a", anchors.gen_time, "anchors/other.tsr", anchors.sha256)
    (tmp_path / "anchors.jsonl").write_text(wrong_file.to_json() + "\n")
    assert any("signed answer is missing" in p for p in problems())
    (tmp_path / "anchors.jsonl").write_text(line + "garbage\n" + line)
    assert any("bad anchor line" in p for p in problems())
    # a line for a seq the log does not have (the log was cut back)
    store.log.write_text("\n".join(store.log.read_text().splitlines()[:1]) + "\n")
    (tmp_path / "anchors.jsonl").write_text(line)
    assert any("the log no longer holds that line" in p for p in problems())


def test_a_cut_off_last_anchor_line_is_a_note_then_cut_before_the_next(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, authority_handler([]), authorities={"a": AUTH["a"]})
    with (tmp_path / "anchors.jsonl").open("ab") as handle:
        handle.write(b'{"authority": "b", "fi')
    report = store.verify()
    assert report.problems == []
    assert any("anchors.jsonl is cut off" in n for n in report.notes)
    run_collect(store, authority_handler([]), authorities=AUTH)
    assert [a.authority for a in store.anchors()[0]] == ["a", "b"]
    assert store.verify().problems == []


def test_an_anchor_line_must_be_exactly_what_the_store_writes(tmp_path: Path) -> None:
    store = filled(tmp_path)
    run_collect(store, authority_handler([]), authorities={"a": AUTH["a"]})
    line = (tmp_path / "anchors.jsonl").read_text().strip()
    (tmp_path / "anchors.jsonl").write_text(line.replace('", "', '","') + "\n")
    assert any("not exactly what the store writes" in p for p in store.verify().problems)


def test_the_length_encoding_edges() -> None:
    assert _tlv(0x04, b"x" * 127)[:2] == b"\x04\x7f"  # the last short form
    assert _tlv(0x04, b"x" * 128)[:3] == b"\x04\x81\x80"  # the first long form
    with pytest.raises(AnchorError, match="bad length"):
        anchor._read(b"\x30\x85\x00\x00\x00\x00\x01x", 0)  # five length bytes: never real
    with pytest.raises(AnchorError, match="bad length"):
        anchor._read(b"\x30\x80", 0)  # indefinite length: not DER


def test_the_size_limit_of_an_answer_is_exact(monkeypatch: pytest.MonkeyPatch) -> None:
    imprint = imprint_of(3, HEAD)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=fake_answer(imprint, _nonce_in(request.content)))

    monkeypatch.setattr(secrets, "randbits", lambda bits: 1 << 62)  # a fixed length
    size = len(fake_answer(imprint, 1 << 62))
    monkeypatch.setattr(anchor, "MAX_ANSWER_BYTES", size)
    request_stamp("https://tsa.example/tsr", imprint, client_for(handler))
    monkeypatch.setattr(anchor, "MAX_ANSWER_BYTES", size - 1)
    with pytest.raises(AnchorError, match="too large"):
        request_stamp("https://tsa.example/tsr", imprint, client_for(handler))


def test_our_own_client_follows_no_redirects_and_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}
    real = httpx.Client

    def factory(**kwargs: object) -> httpx.Client:
        seen.update(kwargs)
        moved = httpx.Response(302, headers={"location": "https://x.example"})
        return real(transport=httpx.MockTransport(lambda r: moved))

    monkeypatch.setattr(httpx, "Client", factory)
    with pytest.raises(AnchorError, match="HTTP 302"):
        request_stamp("https://tsa.example/tsr", imprint_of(3, HEAD))
    assert seen == {"timeout": 30.0, "follow_redirects": False}


def test_the_note_names_the_latest_stamp_not_the_first(tmp_path: Path) -> None:
    store = filled(tmp_path)
    head = store.records()[2].hash
    for authority, when in (("early", WHEN), ("late", WHEN + timedelta(hours=5))):
        answer = fake_answer(imprint_of(3, head), 1, when.strftime("%Y%m%d%H%M%SZ"))
        file = f"anchors/3-{authority}.tsr"
        sha = hashlib.sha256(answer).hexdigest()
        store.add_anchor(Anchor(3, head, authority, when, file, sha), answer)
    notes = store.verify().notes
    assert any("by late" in n and "14:30 UTC" in n for n in notes)


def test_an_anchor_for_the_same_seq_but_another_head_does_not_count(tmp_path: Path) -> None:
    store = filled(tmp_path)
    answer = fake_answer(imprint_of(3, HEAD), 1)
    sha = hashlib.sha256(answer).hexdigest()
    store.add_anchor(Anchor(3, HEAD, "a", WHEN, "anchors/3-a.tsr", sha), answer)
    run = run_collect(store, authority_handler([]), authorities={"a": AUTH["a"]})
    assert run.anchors[0].startswith("anchor a: stamped seq 3")  # not "already stamped"
