"""Anchor the evidence log's head in time with free RFC 3161 timestamp authorities.

A hash chain on its own can be rewritten from the start by someone who recomputes every
hash. A timestamp authority signs "this digest existed at this time", so once the head is
stamped the log can no longer be rewritten past that point without the stamp showing it.
Nothing is paid for and no account is needed: the authorities below answer anyone.

What is stamped is the ASCII text ``SEQ:HASH`` (the line :command:`news collect` prints).
The signed answer (a ``.tsr`` file, with the authority's certificates inside) is kept
under ``anchors/``. This module checks that an answer is for the digest it was asked about
and reads its time; :mod:`ontheclock.news.trust` checks the authority's signature.

DigiCert gives its address as plain ``http``. That is safe here because only a hash is
sent and the answer is signed and carries our nonce, so it is allowed only for an
authority whose root ships in this package (``root_pem``): ``collect`` then always checks
the signature before it keeps the answer. Every other authority, and every root that is
fetched, is reached over ``https`` only. Redirects are never followed.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import httpx

from ontheclock.news.roots import (
    DIGICERT_ROOT_SHA256,
    DIGICERT_TRUSTED_ROOT_G4,
    FREETSA_ROOT_SHA256,
)

MAX_ANSWER_BYTES = 200_000
TIMEOUT_SECONDS = 30.0
DEADLINE_SECONDS = 60.0
MAX_SKEW = timedelta(minutes=1)


@dataclass(frozen=True)
class Authority:
    """A free public timestamp authority and the terms it was used under."""

    name: str
    url: str
    terms: str
    terms_checked: date
    root_sha256: str  # of the root's PEM file (see roots.py)
    root_pem: str | None = None  # shipped here, or None: fetched from ``root_url``
    root_url: str | None = None


AUTHORITIES: tuple[Authority, ...] = (
    Authority(
        "digicert",
        "http://timestamp.digicert.com",
        "DigiCert's page (knowledge.digicert.com, RFC 3161 time-stamp authority server) says "
        "only that it offers a timestamp server; it states nothing on who may use it or on "
        "limits. One request a day is made, nothing is redistributed.",
        date(2026, 12, 24),
        DIGICERT_ROOT_SHA256,
        root_pem=DIGICERT_TRUSTED_ROOT_G4,
    ),
    Authority(
        "freetsa",
        "https://freetsa.org/tsr",
        "FreeTSA's policy page (freetsa.org/freetsa.html): commercial use allowed, at most "
        "one request a second per IP, best effort with no uptime guarantee. One request a "
        "day is made.",
        date(2026, 12, 22),
        FREETSA_ROOT_SHA256,
        root_url="https://freetsa.org/files/cacert.pem",
    ),
)

_SHA256_OID = bytes.fromhex("0609608648016503040201")
_NULL = b"\x05\x00"


class AnchorError(Exception):
    pass


def message_for(seq: int, head: str) -> bytes:
    return f"{seq}:{head}".encode("ascii")


def imprint_of(seq: int, head: str) -> bytes:
    return hashlib.sha256(message_for(seq, head)).digest()


def _tlv(tag: int, content: bytes) -> bytes:
    size = len(content)
    if size < 0x80:
        length = bytes([size])
    else:
        raw = size.to_bytes((size.bit_length() + 7) // 8, "big")
        length = bytes([0x80 | len(raw), *raw])
    return bytes([tag]) + length + content


def _integer(value: int) -> bytes:
    """The shortest DER content of a non-negative integer (a leading zero byte only when
    the top bit would otherwise make it negative)."""
    if value < 0:
        raise AnchorError("only non-negative integers are used")
    raw = value.to_bytes(value.bit_length() // 8 + 1, "big")
    return raw


def build_request(imprint: bytes, nonce: int) -> bytes:
    """A DER ``TimeStampReq``: SHA-256 of ``imprint``, a nonce, and "send your certificates"."""
    if len(imprint) != 32:
        raise AnchorError("a SHA-256 digest is 32 bytes")
    number = _integer(nonce)
    message_imprint = _tlv(0x30, _tlv(0x30, _SHA256_OID + _NULL) + _tlv(0x04, imprint))
    return _tlv(
        0x30, _tlv(0x02, b"\x01") + message_imprint + _tlv(0x02, number) + _tlv(0x01, b"\xff")
    )


def _read(data: bytes, at: int) -> tuple[int, bytes, int]:
    """(tag, content, next offset) of the DER element at ``at``."""
    if at + 2 > len(data):
        raise AnchorError("the answer is cut short")
    tag, first = data[at], data[at + 1]
    at += 2
    if first < 0x80:
        size = first
    else:
        count = first & 0x7F
        if not 1 <= count <= 4 or at + count > len(data):
            raise AnchorError("the answer has a bad length")
        size = int.from_bytes(data[at : at + count], "big")
        at += count
    if at + size > len(data):
        raise AnchorError("the answer is cut short")
    return tag, data[at : at + size], at + size


def _children(content: bytes) -> list[tuple[int, bytes]]:
    out: list[tuple[int, bytes]] = []
    at = 0
    while at < len(content):
        tag, body, at = _read(content, at)
        out.append((tag, body))
    return out


def _expect(items: list[tuple[int, bytes]], index: int, tag: int) -> bytes:
    if index >= len(items) or items[index][0] != tag:
        raise AnchorError("the answer is not a timestamp token")
    return items[index][1]


@dataclass(frozen=True)
class Stamp:
    imprint: bytes
    gen_time: datetime
    nonce: int | None


def parse_answer(answer: bytes) -> Stamp:
    """What a ``TimeStampResp`` says: the digest it covers, the time and the nonce.
    Raises :class:`AnchorError` (and nothing else, whatever the bytes) unless the authority
    granted the stamp."""
    try:
        return _parse(answer)
    except (ValueError, IndexError, UnicodeDecodeError, OverflowError):
        raise AnchorError("the answer is not a readable timestamp") from None


def _parse(answer: bytes) -> Stamp:
    top = _children(_expect(_children(answer), 0, 0x30))
    status = _children(_expect(top, 0, 0x30))
    code = int.from_bytes(_expect(status, 0, 0x02), "big", signed=True)
    if code not in (0, 1):  # granted, granted with modifications
        raise AnchorError(f"the authority refused (status {code})")
    content_info = _children(_expect(top, 1, 0x30))
    signed = _children(_expect(_children(_expect(content_info, 1, 0xA0)), 0, 0x30))
    encap = _children(_expect(signed, 2, 0x30))
    octets = _expect(_children(_expect(encap, 1, 0xA0)), 0, 0x04)
    info = _children(_expect(_children(octets), 0, 0x30))
    imprint = _children(_expect(info, 2, 0x30))
    digest = _expect(imprint, 1, 0x04)
    if _expect(_children(_expect(imprint, 0, 0x30)), 0, 0x06) != _SHA256_OID[2:]:
        raise AnchorError("the answer is not for a SHA-256 digest")
    when = _expect(info, 4, 0x18).decode("ascii", errors="replace")
    nonce = next((int.from_bytes(b, "big") for t, b in info[5:] if t == 0x02), None)
    return Stamp(digest, _generalized(when), nonce)


def _generalized(text: str) -> datetime:
    try:
        return datetime.strptime(text.split(".")[0].rstrip("Z"), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        raise AnchorError("the answer has no readable time") from None


def check_answer(answer: bytes, imprint: bytes, nonce: int | None = None) -> Stamp:
    stamp = parse_answer(answer)
    if stamp.imprint != imprint:
        raise AnchorError("the answer is for a different digest")
    if nonce is not None and stamp.nonce != nonce:
        raise AnchorError("the answer does not carry our nonce")
    return stamp


def request_stamp(
    url: str, imprint: bytes, client: httpx.Client | None = None, *, shipped_root: bool = False
) -> tuple[bytes, Stamp]:
    """Ask one authority. Returns the signed answer and what it says. Raises
    :class:`AnchorError` on any failure; an answer for another digest is never returned.
    ``shipped_root``: the authority's root ships here, so ``http`` is allowed too; the
    caller must then check the signature before it trusts the answer."""
    if not url.startswith(("https://", "http://") if shipped_root else "https://"):
        raise AnchorError("authorities are reached over https only")
    nonce = secrets.randbits(63)
    owned = client is None
    http = client or httpx.Client(timeout=TIMEOUT_SECONDS, follow_redirects=False)
    try:
        answer = _post(http, url, build_request(imprint, nonce))
    except httpx.HTTPError as exc:
        raise AnchorError(f"{type(exc).__name__}") from None
    finally:
        if owned:
            http.close()
    return answer, check_answer(answer, imprint, nonce)


def _post(http: httpx.Client, url: str, query: bytes) -> bytes:
    """The answer's bytes: read in pieces, stopped at the size limit and the deadline."""
    started = time.monotonic()
    headers = {"Content-Type": "application/timestamp-query"}
    with http.stream("POST", url, content=query, headers=headers) as response:
        if response.status_code != 200:
            raise AnchorError(f"HTTP {response.status_code}")
        body = bytearray()
        for piece in response.iter_bytes():
            body += piece
            if len(body) > MAX_ANSWER_BYTES:
                raise AnchorError("the answer is empty or too large")
            if time.monotonic() - started > DEADLINE_SECONDS:
                raise AnchorError("the answer took too long")
    if not body:
        raise AnchorError("the answer is empty or too large")
    return bytes(body)


ANCHORS = "anchors.jsonl"
ANCHOR_DIR = "anchors"


@dataclass(frozen=True)
class Anchor:
    """One stamped head: which line of the log, who stamped it, when, and the file."""

    seq: int
    head: str
    authority: str
    gen_time: datetime
    file: str
    sha256: str

    def to_json(self) -> str:
        return json.dumps(
            {
                "authority": self.authority,
                "file": self.file,
                "genTime": self.gen_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "head": self.head,
                "seq": self.seq,
                "sha256": self.sha256,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, line: str) -> Anchor:
        try:
            raw = json.loads(line)
            if set(raw) != {"authority", "file", "genTime", "head", "seq", "sha256"}:
                raise ValueError("fields")
            seq = raw["seq"]
            if type(seq) is not int or seq < 1:
                raise ValueError("seq")
            texts = [raw[k] for k in ("authority", "file", "genTime", "head", "sha256")]
            if not all(isinstance(t, str) for t in texts):
                raise ValueError("text")
            when = datetime.strptime(raw["genTime"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except (ValueError, TypeError):
            raise AnchorError(f"bad anchor line: {line[:80]!r}") from None
        return cls(seq, raw["head"], raw["authority"], when, raw["file"], raw["sha256"])
