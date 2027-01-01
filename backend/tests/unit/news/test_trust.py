"""The signature check: a good answer passes, and every kind of change to it fails."""

from __future__ import annotations

import hashlib
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7

from ontheclock.news import anchor
from ontheclock.news.anchor import (
    AnchorError,
    Authority,
    check_answer,
    imprint_of,
    parse_answer,
)
from ontheclock.news.fetch import Fetcher
from ontheclock.news.trust import check_signature, fetch_root, load_roots, pinned_roots
from tests.unit.news.fake_tsa import FakeTsa, make_certificate, pem, sha256_text
from tests.unit.news.real_answer import REAL, REAL_CA

WHEN = datetime(2027, 3, 1, 9, 30, tzinfo=UTC)
IMPRINT = imprint_of(3, "ab" * 32)
TSA = FakeTsa(name="T", intermediate=True)
ROOTS = [TSA.root]


# real answers got on the owner's PC on 24 December 2026
REAL_ANSWERS = Path(__file__).parents[2] / "fixtures/news"


def good() -> bytes:
    return TSA.answer(IMPRINT, 99, WHEN)


def refused(answer: bytes, roots: list[x509.Certificate] = ROOTS, when: datetime = WHEN) -> str:
    with pytest.raises(AnchorError) as raised:
        check_signature(answer, roots, when)
    return str(raised.value)


def test_a_good_answer_is_accepted_with_and_without_an_intermediate() -> None:
    assert check_signature(good(), ROOTS, WHEN) == "CN=T Signer"
    plain = FakeTsa(name="P")
    assert check_signature(plain.answer(IMPRINT, None, WHEN), [plain.root], WHEN) == "CN=P Signer"


def test_the_real_openssl_answer_is_accepted_by_its_own_root() -> None:
    stamp = parse_answer(REAL)
    assert check_signature(REAL, load_roots(REAL_CA), stamp.gen_time) == "CN=Test TSA"
    assert "chain" in refused(REAL, ROOTS, stamp.gen_time)  # another root
    assert "not valid at the time" in refused(
        REAL, load_roots(REAL_CA), datetime(2020, 1, 1, tzinfo=UTC)
    )


def test_every_changed_byte_of_the_real_answer_is_refused_or_read_differently() -> None:
    """Flip each of 400 spread-out bytes: the signature check must fail (or the parse)."""
    stamp = parse_answer(REAL)
    roots = load_roots(REAL_CA)
    for index in range(0, len(REAL), 6):
        broken = bytearray(REAL)
        broken[index] ^= 0x01
        try:
            check_signature(bytes(broken), roots, stamp.gen_time)
        except AnchorError:
            continue
        # accepted: only possible if the byte is not covered by anything signed (the
        # status code, the unsigned wrapper): then the read must be unchanged or refused
        try:
            read = parse_answer(bytes(broken))
        except AnchorError:
            continue
        assert read == stamp, index


def test_a_changed_time_or_serial_in_the_signed_content_is_refused() -> None:
    answer = good()
    stamped = b"20270301093000Z"
    assert stamped in answer
    assert "does not cover" in refused(answer.replace(stamped, b"20260301093000Z"))
    serial = answer.index(b"\x02\x01\x07")  # the TSTInfo serial number
    changed = answer[:serial] + b"\x02\x01\x08" + answer[serial + 3 :]
    assert "does not cover" in refused(changed)


def test_a_changed_signature_or_signer_certificate_is_refused() -> None:
    answer = good()
    last = bytearray(answer)
    last[-1] ^= 0x01  # the end of the signature
    assert "no certificate in the answer made this signature" in refused(bytes(last))
    signer = TSA.signer.public_bytes(serialization.Encoding.DER)
    at = answer.index(signer)
    broken = bytearray(answer)
    broken[at + len(signer) - 3] ^= 0x01  # inside the certificate's own signature
    assert refused(bytes(broken))  # any refusal: the chain no longer holds
    # a signer certificate carrying a different key (same name and serial) is not the signer
    other = make_certificate(
        "T Signer", ec.generate_private_key(ec.SECP256R1()), "T Issuing",
        ec.generate_private_key(ec.SECP256R1()), ca=False, timestamping=True, serial=42,
    )  # fmt: skip
    swapped = answer.replace(signer, other.public_bytes(serialization.Encoding.DER))
    assert refused(swapped)


def test_a_wrong_key_or_wrong_content_digest_is_refused() -> None:
    stranger = ec.generate_private_key(ec.SECP256R1())
    assert "no certificate" in refused(TSA.answer(IMPRINT, 1, WHEN, key=stranger))
    assert "does not cover" in refused(TSA.answer(IMPRINT, 1, WHEN, digest_of=b"something else"))


def test_a_wrong_root_or_no_root_is_refused() -> None:
    other = FakeTsa(name="O")
    assert "does not chain to a trusted root" in refused(good(), [other.root])
    assert "does not chain to a trusted root" in refused(good(), [])
    # pinning the issuing certificate instead of the root is allowed: it is still pinned
    assert check_signature(good(), [TSA.chain[0]], WHEN)


def test_certificates_must_be_valid_when_stamped_and_fit_for_timestamps() -> None:
    soon = FakeTsa(signer_not_after=WHEN - timedelta(days=1))
    assert "not valid at the time" in refused(soon.answer(IMPRINT, 1, WHEN), [soon.root])
    later = FakeTsa(signer_not_before=WHEN + timedelta(days=1))
    assert "not valid at the time" in refused(later.answer(IMPRINT, 1, WHEN), [later.root])
    # the same stamp is good if it is dated while the certificate was valid
    assert check_signature(soon.answer(IMPRINT, 1, WHEN - timedelta(days=2)), [soon.root],
                           WHEN - timedelta(days=2))  # fmt: skip
    unfit = FakeTsa(timestamping=False)
    assert "may not sign timestamps" in refused(unfit.answer(IMPRINT, 1, WHEN), [unfit.root])


def test_an_answer_without_certificates_is_refused() -> None:
    assert refused(TSA.answer(IMPRINT, 1, WHEN, include_certs=False))


def test_a_certificate_that_is_not_a_ca_cannot_issue() -> None:
    root_key = ec.generate_private_key(ec.SECP256R1())
    root = make_certificate("R", root_key, "R", root_key, ca=True)
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    not_a_ca = make_certificate("M", leaf_key, "R", root_key, ca=False, serial=2)
    tsa = FakeTsa(name="Q")
    forged = make_certificate(
        "Q Signer", tsa.key, "M", leaf_key, ca=False, timestamping=True, serial=42
    )
    tsa.signer, tsa.chain = forged, [not_a_ca]
    assert "does not chain" in refused(tsa.answer(IMPRINT, 1, WHEN), [root])


def test_a_chain_too_long_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ontheclock.news.trust.MAX_DEPTH", 1)
    assert "too long" in refused(good())


def test_garbage_and_unsupported_answers_are_refused_not_crashed_on() -> None:
    for garbage in (b"", b"\x30\x00", b"\x30\x03\x30\x00\x30", good()[:-5], good()[:100]):
        assert refused(garbage)


def test_random_damage_never_escapes_as_another_error() -> None:
    rng = random.Random(451)  # noqa: S311
    answer = good()
    for _ in range(3000):
        broken = bytearray(answer)
        for _ in range(rng.randint(1, 3)):
            broken[rng.randrange(len(broken))] = rng.randrange(256)
        try:
            check_signature(bytes(broken), ROOTS, WHEN)
        except AnchorError:
            continue


def test_random_damage_to_a_real_answer_is_an_anchor_error_or_a_read() -> None:
    """The fuzz from the review of PR 451: 717 of 20,000 mutations raised UnicodeDecodeError."""
    rng = random.Random(7)  # noqa: S311
    for _ in range(20_000):
        broken = bytearray(REAL[:400])
        for _ in range(rng.randint(1, 4)):
            broken[rng.randrange(len(broken))] = rng.randrange(256)
        try:
            parse_answer(bytes(broken))
        except AnchorError:
            continue


def test_a_time_with_a_byte_that_is_not_ascii_is_an_anchor_error() -> None:
    answer = good().replace(b"20270301093000Z", b"2027030109300\xe9Z")
    with pytest.raises(AnchorError):
        parse_answer(answer)
    assert refused(answer)


# ------------------------------------------------------------ the pinned roots


def authority(sha: str, pem_text: str | None = None, url: str | None = None) -> Authority:
    return Authority("x", "https://x.example/tsr", "t", WHEN.date(), sha, pem_text, url)


def test_a_shipped_root_must_have_the_pinned_hash() -> None:
    roots = pinned_roots(authority(TSA.root_sha256, TSA.root_pem), Path("/nowhere"))
    assert roots is not None
    assert roots[0] == TSA.root
    with pytest.raises(AnchorError, match="not the pinned one"):
        pinned_roots(authority("0" * 64, TSA.root_pem), Path("/nowhere"))


def test_a_fetched_root_is_read_from_the_folder_only_with_the_pinned_hash(tmp_path: Path) -> None:
    wanted = authority(TSA.root_sha256, url="https://x.example/root.pem")
    assert pinned_roots(wanted, tmp_path) is None
    (tmp_path / "x.pem").write_text(TSA.root_pem)
    assert pinned_roots(wanted, tmp_path) == [TSA.root]
    (tmp_path / "x.pem").write_text(FakeTsa(name="Z").root_pem)
    with pytest.raises(AnchorError, match="not the pinned one"):
        pinned_roots(wanted, tmp_path)
    (tmp_path / "x.pem").write_text("not a certificate")
    with pytest.raises(AnchorError):
        pinned_roots(authority(sha256_text("not a certificate"), url="https://x/y"), tmp_path)


def fetcher_serving(body: bytes | int, seen: list[str]) -> Fetcher:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if isinstance(body, int):
            return httpx.Response(body)
        return httpx.Response(200, content=body)

    return Fetcher(
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=lambda s: None,
        min_interval=0,
    )


def test_fetch_root_keeps_only_the_pinned_file_and_only_from_its_own_host(tmp_path: Path) -> None:
    seen: list[str] = []
    wanted = authority(TSA.root_sha256, url="https://x.example/root.pem")
    fetch_root(wanted, fetcher_serving(TSA.root_pem.encode(), seen), tmp_path / "roots")
    assert seen == ["https://x.example/root.pem"]
    assert (tmp_path / "roots/x.pem").read_bytes() == TSA.root_pem.encode()
    assert not list((tmp_path / "roots").glob("*.part"))
    with pytest.raises(AnchorError, match="not the pinned one"):
        fetch_root(wanted, fetcher_serving(b"other", []), tmp_path / "r2")
    assert not (tmp_path / "r2").exists()
    with pytest.raises(AnchorError, match="could not be fetched"):
        fetch_root(wanted, fetcher_serving(500, []), tmp_path / "r3")
    shipped = authority(TSA.root_sha256, TSA.root_pem)
    fetch_root(shipped, fetcher_serving(b"", seen), tmp_path / "r4")  # nothing to fetch
    assert len(seen) == 1
    assert hashlib.sha256(TSA.root_pem.encode()).hexdigest() == TSA.root_sha256
    assert pem(TSA.root) == TSA.root_pem
    assert anchor.AUTHORITIES  # the registry is what verify reads


def test_a_root_file_larger_than_a_certificate_is_not_taken(tmp_path: Path) -> None:
    wanted = authority(TSA.root_sha256, url="https://x.example/root.pem")
    with pytest.raises(AnchorError, match="could not be fetched"):
        fetch_root(wanted, fetcher_serving(b"x" * 20_001, []), tmp_path / "big")
    assert not (tmp_path / "big").exists()


def _real_roots(authority: Authority, answer: bytes, folder: Path) -> list[x509.Certificate]:
    """The pinned roots. FreeTSA's is not shipped, but its answer carries it: only the
    certificate with the pinned hash is taken."""
    if authority.root_pem is None:
        top = anchor._children(anchor._expect(anchor._children(answer), 0, 0x30))
        token = anchor._tlv(0x30, top[1][1])
        carried = [
            c.public_bytes(serialization.Encoding.PEM)
            for c in pkcs7.load_der_pkcs7_certificates(token)
        ]
        (root,) = [p for p in carried if hashlib.sha256(p).hexdigest() == authority.root_sha256]
        (folder / f"{authority.name}.pem").write_bytes(root)
    roots = pinned_roots(authority, folder)
    assert roots is not None
    return roots


@pytest.mark.parametrize(
    ("name", "file", "seq", "head", "stamped"),
    [
        (
            "freetsa",
            "15-freetsa.tsr",
            15,
            "6664cdbe2a0adb293714fb2e3437763eb65dea8d923e7b35bc4b6c5dfb4bfb88",
            datetime(2026, 12, 24, 23, 29, 23, tzinfo=UTC),
        ),
        ("digicert", "1-digicert.tsr", 1, "0" * 64, datetime(2026, 12, 24, 23, 35, 22, tzinfo=UTC)),
    ],
)
def test_a_real_answer_verifies_against_the_pinned_root(
    tmp_path: Path, name: str, file: str, seq: int, head: str, stamped: datetime
) -> None:
    answer = (REAL_ANSWERS / file).read_bytes()
    authority_ = next(a for a in anchor.AUTHORITIES if a.name == name)
    roots = _real_roots(authority_, answer, tmp_path)
    imprint = imprint_of(seq, head)
    stamp = check_answer(answer, imprint)
    assert stamp.gen_time.replace(microsecond=0) == stamped
    check_signature(answer, roots, stamp.gen_time)
    # one changed byte in the signed part: the digest the answer says it stamped
    assert answer.count(imprint) == 1
    at = answer.index(imprint)
    changed = answer[:at] + bytes([answer[at] ^ 1]) + answer[at + 1 :]
    with pytest.raises(AnchorError):
        check_signature(changed, roots, stamp.gen_time)
