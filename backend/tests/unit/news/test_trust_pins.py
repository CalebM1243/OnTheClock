"""Known-answer pins for the timestamp code: each test fails if one rule is removed."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import ExtendedKeyUsageOID

from ontheclock.news import anchor
from ontheclock.news.anchor import AnchorError, imprint_of, parse_answer, request_stamp
from ontheclock.news.trust import check_signature
from tests.unit.news.fake_tsa import (
    SHA1,
    FakeTsa,
    make_certificate,
)
from tests.unit.news.test_anchor import _nonce_in, client_for, fake_answer

WHEN = datetime(2027, 3, 1, 9, 30, tzinfo=UTC)
IMPRINT = imprint_of(3, "ab" * 32)
TSA = FakeTsa(name="T")


def refused(
    answer: bytes, roots: list[x509.Certificate] | None = None, when: datetime = WHEN
) -> str:
    with pytest.raises(AnchorError) as raised:
        check_signature(answer, roots or [TSA.root], when)
    return str(raised.value)


def test_the_request_is_exactly_what_openssl_reads() -> None:
    """Checked with `openssl ts -query -text`: sha256, this digest, this nonce, certs wanted."""
    request = anchor.build_request(bytes(range(32)), 0x0102030405060708)
    assert request.hex() == (
        "30430201013031300d06096086480165030402010500042000010203040506070809"
        "0a0b0c0d0e0f101112131415161718191a1b1c1d1e1f020801020304050607080101ff"
    )


def test_the_signed_content_must_be_a_timestamp() -> None:
    assert "not a timestamp" in refused(
        TSA.answer(IMPRINT, 1, WHEN, content_type=bytes.fromhex("06032a0304"))
    )
    plain = FakeTsa(name="N")
    answer = plain.answer(IMPRINT, 1, WHEN)
    assert check_signature(answer, [plain.root], WHEN)


def test_signed_attributes_must_each_appear_once_with_one_value() -> None:
    from ontheclock.news.anchor import _tlv
    from tests.unit.news.fake_tsa import MESSAGE_DIGEST

    twice = _tlv(0x30, MESSAGE_DIGEST + _tlv(0x31, _tlv(0x04, b"x" * 32)))
    assert "repeat or lack a value" in refused(TSA.answer(IMPRINT, 1, WHEN, extra_attrs=twice))
    two_values = _tlv(
        0x30, bytes.fromhex("06032a0399") + _tlv(0x31, _tlv(0x04, b"a") + _tlv(0x04, b"b"))
    )
    assert "repeat or lack a value" in refused(TSA.answer(IMPRINT, 1, WHEN, extra_attrs=two_values))
    no_value = _tlv(0x30, bytes.fromhex("06032a039a") + _tlv(0x31, b""))
    assert "repeat or lack a value" in refused(TSA.answer(IMPRINT, 1, WHEN, extra_attrs=no_value))
    one_more = _tlv(0x30, bytes.fromhex("06032a039b") + _tlv(0x31, _tlv(0x04, b"a")))
    assert check_signature(TSA.answer(IMPRINT, 1, WHEN, extra_attrs=one_more), [TSA.root], WHEN)


def test_the_signer_identifier_must_name_a_certificate_that_made_the_signature() -> None:
    answer = TSA.answer(IMPRINT, 1, WHEN, sid_serial=4242)
    assert "no certificate in the answer made this signature" in refused(answer)


def test_certificate_validity_is_inclusive_at_both_ends() -> None:
    until = FakeTsa(signer_not_after=WHEN)
    assert check_signature(until.answer(IMPRINT, 1, WHEN), [until.root], WHEN)
    one_late = FakeTsa(signer_not_after=WHEN - timedelta(seconds=1))
    assert "not valid at the time" in refused(one_late.answer(IMPRINT, 1, WHEN), [one_late.root])
    since = FakeTsa(signer_not_before=WHEN)
    assert check_signature(since.answer(IMPRINT, 1, WHEN), [since.root], WHEN)
    one_early = FakeTsa(signer_not_before=WHEN + timedelta(seconds=1))
    assert "not valid at the time" in refused(one_early.answer(IMPRINT, 1, WHEN), [one_early.root])


def test_the_root_must_be_valid_when_stamped_too() -> None:
    expired = FakeTsa(root_not_after=WHEN - timedelta(days=1))
    assert "not valid at the time" in refused(expired.answer(IMPRINT, 1, WHEN), [expired.root])
    assert check_signature(
        expired.answer(IMPRINT, 1, WHEN - timedelta(days=2)),
        [expired.root],
        WHEN - timedelta(days=2),
    )


def test_a_signer_certificate_for_another_purpose_is_refused() -> None:
    web = FakeTsa(usage_oid=ExtendedKeyUsageOID.SERVER_AUTH)
    assert "may not sign timestamps" in refused(web.answer(IMPRINT, 1, WHEN), [web.root])


def test_a_certificate_that_signs_itself_is_not_its_own_root() -> None:
    selfsigned = FakeTsa(name="S")
    selfsigned.signer = make_certificate(
        "S Signer",
        selfsigned.key,
        "S Signer",
        selfsigned.key,
        ca=True,
        timestamping=True,
        serial=42,
    )
    other = FakeTsa(name="Other")
    assert "does not chain to a trusted root" in refused(
        selfsigned.answer(IMPRINT, 1, WHEN), [other.root]
    )


def test_algorithms_that_are_not_accepted_are_named() -> None:
    sha1 = TSA.answer(IMPRINT, 1, WHEN, digest_oid=SHA1)
    assert "digest algorithm that is not accepted" in refused(sha1)
    odd = TSA.answer(IMPRINT, 1, WHEN, signature_oid=bytes.fromhex("06032a0377"))
    assert "signature algorithm that is not accepted" in refused(odd)


def test_sha384_and_rsa_signers_are_accepted() -> None:
    wide = FakeTsa(name="W", sha384=True)
    assert check_signature(wide.answer(IMPRINT, 1, WHEN), [wide.root], WHEN)
    rsa_signer = FakeTsa(name="R", use_rsa=True)  # rsaEncryption: the hash is the digest's
    assert check_signature(rsa_signer.answer(IMPRINT, 1, WHEN), [rsa_signer.root], WHEN)
    both = FakeTsa(name="B", use_rsa=True, sha384=True)
    assert check_signature(both.answer(IMPRINT, 1, WHEN), [both.root], WHEN)
    assert hashes.SHA384().name == "sha384"


def test_a_digest_of_another_kind_than_the_signature_names_fails() -> None:
    wide = FakeTsa(name="W", sha384=True)
    mixed = wide.answer(IMPRINT, 1, WHEN, signature_oid=bytes.fromhex("06082a8648ce3d040302"))
    assert refused(mixed, [wide.root])  # the signature is not one the key made over that hash


# ------------------------------------------------------------------ the answer's own checks


def test_only_sha256_answers_are_for_us() -> None:
    sha1_imprint = fake_answer(IMPRINT, 1)
    assert parse_answer(sha1_imprint).imprint == IMPRINT
    other = sha1_imprint.replace(
        bytes.fromhex("0609608648016503040201"), bytes.fromhex("0609608648016503040202")
    )
    with pytest.raises(AnchorError, match="not for a SHA-256 digest"):
        parse_answer(other)


def test_a_negative_status_is_a_refusal() -> None:
    with pytest.raises(AnchorError, match="refused"):
        parse_answer(fake_answer(IMPRINT, 1, status=-1))


def test_the_answer_has_a_total_deadline_and_an_exact_size_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=fake_answer(IMPRINT, _nonce_in(request.content)))

    monkeypatch.setattr(anchor, "DEADLINE_SECONDS", -1.0)
    with pytest.raises(AnchorError, match="took too long"):
        request_stamp("https://tsa.example/tsr", IMPRINT, client_for(handler))
    monkeypatch.undo()
    with pytest.raises(AnchorError, match="empty or too large"):
        request_stamp("https://tsa.example/tsr", IMPRINT, client_for(lambda r: httpx.Response(200)))
