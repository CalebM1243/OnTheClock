from __future__ import annotations

import hashlib
import secrets
from collections.abc import Callable
from datetime import UTC, date, datetime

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
    return _tlv(0x30, _tlv(0x30, _tlv(0x02, status.to_bytes(1, "big", signed=True))) + token)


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


def test_http_is_accepted_only_for_an_authority_with_a_shipped_root() -> None:
    imprint = imprint_of(2, HEAD)
    schemes: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        schemes.append(request.url.scheme)
        return httpx.Response(200, content=fake_answer(imprint, _nonce_in(request.content)))

    _, stamp = request_stamp("http://tsa.example", imprint, client_for(handler), shipped_root=True)
    assert stamp.imprint == imprint
    assert schemes == ["http"]
    with pytest.raises(AnchorError, match="https"):
        request_stamp("http://tsa.example", imprint, client_for(handler))
    with pytest.raises(AnchorError, match="https"):
        request_stamp("ftp://tsa.example", imprint, client_for(handler), shipped_root=True)
    assert schemes == ["http"]  # nothing refused was sent


def test_the_default_authorities_are_free_and_have_their_terms_on_record() -> None:
    assert [a.name for a in anchor.AUTHORITIES] == ["digicert", "freetsa"]
    for authority in anchor.AUTHORITIES:
        assert authority.terms
        assert len(authority.root_sha256) == 64
        assert (authority.root_pem is None) != (authority.root_url is None)
    digicert, freetsa = anchor.AUTHORITIES
    assert digicert.url == "http://timestamp.digicert.com"
    assert digicert.terms_checked == date(2026, 12, 24)
    assert freetsa.url == "https://freetsa.org/tsr"
    assert freetsa.terms_checked == date(2026, 12, 22)
    assert digicert.root_pem is not None
    assert hashlib.sha256(digicert.root_pem.encode()).hexdigest() == digicert.root_sha256
    assert freetsa.root_url == "https://freetsa.org/files/cacert.pem"
    assert freetsa.root_sha256 == "2151b61137ffa86bf664691ba67e7da0b19f98c758e3d228d5d8ebf27e044438"


def test_digicerts_shipped_root_is_the_published_one() -> None:
    from cryptography.hazmat.primitives import hashes

    from ontheclock.news.trust import load_roots

    (root,) = load_roots(anchor.AUTHORITIES[0].root_pem or "")
    assert root.fingerprint(hashes.SHA256()).hex().upper() == (
        "552F7BDCF1A7AF9E6CE672017F4F12ABF77240C78E761AC203D1D9D20AC89988"
    )
    assert (
        root.subject.rfc4514_string()
        == "CN=DigiCert Trusted Root G4,OU=www.digicert.com,O=DigiCert Inc,C=US"
    )
    assert root.not_valid_after_utc.year == 2038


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
