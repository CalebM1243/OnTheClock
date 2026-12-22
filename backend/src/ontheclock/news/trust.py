"""Check the signature on a timestamp answer (RFC 3161 / CMS SignedData).

Reading the digest and the time out of an answer proves nothing: anyone can build one.
What makes it evidence is the authority's signature, so this checks all of it, with the
``cryptography`` package and no network:

* the signed attributes hold the SHA-256/384/512 of the signed ``TSTInfo`` (which holds the
  digest and the time) and say it is a ``TSTInfo``;
* the signature over the signed attributes verifies with the signer certificate's key;
* the signer certificate is one of those in the answer, is valid at the stamped time, and
  may sign timestamps (extended key usage ``timeStamping``);
* it chains, through certificates in the answer that are valid at the stamped time and
  allowed to sign certificates, to a root we pinned (:mod:`ontheclock.news.roots`).

Validity is judged at the time stamped, not today, so an honest stamp stays good after the
authority's certificate expires or is replaced. Revocation is not checked.
"""

from __future__ import annotations

import hashlib
import warnings
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.utils import CryptographyDeprecationWarning
from cryptography.x509.oid import ExtendedKeyUsageOID

from ontheclock.news.anchor import AnchorError, Authority, _children, _expect, _tlv
from ontheclock.news.fetch import Fetcher, FetchError

MAX_DEPTH = 6
_HASHES: dict[str, tuple[type[hashes.HashAlgorithm], str]] = {
    "608648016503040201": (hashes.SHA256, "sha256"),
    "608648016503040202": (hashes.SHA384, "sha384"),
    "608648016503040203": (hashes.SHA512, "sha512"),
}
# signature algorithm OID -> hash (None: the digest algorithm of the signer says which)
_SIGNATURES: dict[str, type[hashes.HashAlgorithm] | None] = {
    "2a864886f70d010101": None,  # rsaEncryption
    "2a864886f70d01010b": hashes.SHA256,
    "2a864886f70d01010c": hashes.SHA384,
    "2a864886f70d01010d": hashes.SHA512,
    "2a8648ce3d040302": hashes.SHA256,  # ecdsa-with-SHA256
    "2a8648ce3d040303": hashes.SHA384,
    "2a8648ce3d040304": hashes.SHA512,
}
_MESSAGE_DIGEST = "2a864886f70d010904"
_CONTENT_TYPE = "2a864886f70d010903"
_TST_INFO = "2a864886f70d0109100104"


def load_roots(pem: str) -> list[x509.Certificate]:
    try:
        return x509.load_pem_x509_certificates(pem.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise AnchorError("the root certificate file is not a PEM certificate") from None


def check_signature(answer: bytes, roots: Sequence[x509.Certificate], when: datetime) -> str:
    """Raise :class:`AnchorError` unless ``answer`` is signed by a certificate that chains to
    one of ``roots`` and was valid at ``when`` (the time inside the answer). Returns the
    signer's common name."""
    stage = ["reading the answer"]  # what was being checked if something unexpected fails
    try:
        with warnings.catch_warnings():
            # a certificate that breaks RFC 5280 (a serial that is not positive) is refused.
            # (Changing this to "ignore" survives the tests: such a certificate is still
            # refused later, because the byte change that made it breaks its own signature.)
            warnings.simplefilter("error", CryptographyDeprecationWarning)
            return _check(answer, roots, when, stage)
    except (
        CryptographyDeprecationWarning,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        OverflowError,
        InvalidSignature,
        UnsupportedAlgorithm,
        x509.InvalidVersion,
    ) as exc:
        detail = f"{type(exc).__name__}: {exc}"[:120]
        raise AnchorError(f"the signature is not good while {stage[0]} ({detail})") from None


def _check(
    answer: bytes, roots: Sequence[x509.Certificate], when: datetime, stage: list[str]
) -> str:
    signed = _signed_data(answer)
    items = _children(signed)
    tst_info = _expect(_children(_expect(_children(_expect(items, 2, 0x30)), 1, 0xA0)), 0, 0x04)
    stage[0] = "reading the certificates"
    certs = [
        x509.load_der_x509_certificate(_tlv(0x30, body))
        for tag, content in items[3:]
        if tag == 0xA0
        for _, body in _children(content)
    ]
    stage[0] = "reading the signer"
    info = _children(_expect([i for i in items[3:] if i[0] == 0x31], 0, 0x31))
    sid, digest_alg, attrs_raw, sig_alg, signature = _signer_fields(_children(info[0][1]))
    algo, label = _digest_algorithm(digest_alg)
    attrs = _attributes(attrs_raw)
    if not _is_oid(attrs.get(_CONTENT_TYPE), _TST_INFO):
        raise AnchorError("the signed content is not a timestamp")
    if attrs.get(_MESSAGE_DIGEST) != hashlib.new(label, tst_info).digest():
        raise AnchorError("the signature does not cover this timestamp")
    stage[0] = "verifying the signature"
    signed_bytes = _tlv(0x31, attrs_raw)
    signer = _signer_certificate(certs, sid, signed_bytes, signature, sig_alg, algo)
    stage[0] = "checking the certificate chain"
    _check_chain(signer, certs, roots, when)
    return signer.subject.rfc4514_string()


def _is_oid(value: bytes | None, hex_oid: str) -> bool:
    return value is not None and value == bytes.fromhex(hex_oid)


def _signed_data(answer: bytes) -> bytes:
    top = _children(_expect(_children(answer), 0, 0x30))
    content_info = _children(_expect(top, 1, 0x30))
    return _expect(_children(_expect(content_info, 1, 0xA0)), 0, 0x30)


def _signer_fields(info: list[tuple[int, bytes]]) -> tuple[bytes, bytes, bytes, bytes, bytes]:
    """(sid, digest algorithm OID, signed attributes, signature algorithm OID, signature)."""
    sid = info[1][1]
    digest_alg = _expect(_children(_expect(info, 2, 0x30)), 0, 0x06)
    attrs = _expect(info, 3, 0xA0)
    sig_alg = _expect(_children(_expect(info, 4, 0x30)), 0, 0x06)
    return sid, digest_alg, attrs, sig_alg, _expect(info, 5, 0x04)


def _digest_algorithm(oid: bytes) -> tuple[type[hashes.HashAlgorithm], str]:
    if oid.hex() not in _HASHES:
        raise AnchorError("the signer uses a digest algorithm that is not accepted")
    return _HASHES[oid.hex()]


def _attributes(content: bytes) -> dict[str, bytes]:
    """OID (hex) -> the value of each signed attribute that has exactly one value."""
    out: dict[str, bytes] = {}
    for _, attribute in _children(content):
        parts = _children(attribute)
        oid = _expect(parts, 0, 0x06).hex()
        values = _children(_expect(parts, 1, 0x31))
        if oid in out or len(values) != 1:
            raise AnchorError("the signed attributes repeat or lack a value")
        out[oid] = values[0][1]
    return out


def _signer_certificate(
    certs: list[x509.Certificate],
    sid: bytes,
    signed: bytes,
    signature: bytes,
    sig_alg: bytes,
    algo: type[hashes.HashAlgorithm],
) -> x509.Certificate:
    if sig_alg.hex() not in _SIGNATURES:
        raise AnchorError("the signer uses a signature algorithm that is not accepted")
    hash_class = _SIGNATURES[sig_alg.hex()] or algo
    serial = _serial_of(sid)
    for cert in certs:
        if cert.serial_number != serial:
            continue
        try:
            _verify(cert, signature, signed, hash_class())
        except (InvalidSignature, UnsupportedAlgorithm, TypeError, ValueError):
            continue
        return cert
    raise AnchorError("no certificate in the answer made this signature")


def _serial_of(sid: bytes) -> int:
    """The serial number in an IssuerAndSerialNumber (the form timestamp authorities use)."""
    parts = _children(sid)
    return int.from_bytes(_expect(parts, 1, 0x02), "big", signed=True)


def _verify(
    cert: x509.Certificate, signature: bytes, data: bytes, algorithm: hashes.HashAlgorithm
) -> None:
    key = cert.public_key()
    if isinstance(key, rsa.RSAPublicKey):
        key.verify(signature, data, padding.PKCS1v15(), algorithm)
    elif isinstance(key, ec.EllipticCurvePublicKey):
        key.verify(signature, data, ec.ECDSA(algorithm))
    else:
        raise TypeError("an unsupported key type")


def _check_chain(
    signer: x509.Certificate,
    pool: list[x509.Certificate],
    roots: Sequence[x509.Certificate],
    when: datetime,
) -> None:
    try:
        usage = signer.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    except x509.ExtensionNotFound:
        raise AnchorError("the signer certificate may not sign timestamps") from None
    if ExtendedKeyUsageOID.TIME_STAMPING not in usage:
        raise AnchorError("the signer certificate may not sign timestamps")
    current = signer
    for _ in range(MAX_DEPTH):
        _check_valid(current, when)
        issuer = _issuer(current, roots, when) or _issuer(current, pool, when)
        if issuer is None:
            raise AnchorError("the signer does not chain to a trusted root")
        if issuer in roots:
            _check_valid(issuer, when)
            return
        current = issuer
    raise AnchorError("the certificate chain is too long")


def _issuer(
    cert: x509.Certificate, candidates: Sequence[x509.Certificate], when: datetime
) -> x509.Certificate | None:
    for candidate in candidates:
        if candidate == cert:
            continue
        try:
            cert.verify_directly_issued_by(candidate)
            constraints = candidate.extensions.get_extension_for_class(x509.BasicConstraints)
        except (
            InvalidSignature,
            UnsupportedAlgorithm,
            ValueError,
            TypeError,
            x509.ExtensionNotFound,
        ):
            continue
        if constraints.value.ca:
            return candidate
    return None


def _check_valid(cert: x509.Certificate, when: datetime) -> None:
    if not cert.not_valid_before_utc <= when <= cert.not_valid_after_utc:
        raise AnchorError("a certificate was not valid at the time stamped")


# ------------------------------------------------------------------ the pinned roots


def pinned_roots(authority: Authority, folder: Path) -> list[x509.Certificate] | None:
    """The roots an authority's answers are checked against: the one shipped here, or the
    one kept in ``folder`` by :func:`fetch_root`. ``None`` when there is none yet. Raises
    :class:`AnchorError` when a file is there but is not the pinned one (never trusted)."""
    pem = authority.root_pem
    if pem is None:
        path = folder / f"{authority.name}.pem"
        if not path.is_file():
            return None
        pem = path.read_bytes().decode("ascii", errors="replace")
    if hashlib.sha256(pem.encode("ascii", errors="replace")).hexdigest() != authority.root_sha256:
        raise AnchorError(f"the root certificate for {authority.name} is not the pinned one")
    return load_roots(pem)


def fetch_root(authority: Authority, fetcher: Fetcher, folder: Path) -> None:
    """Download an authority's root once and keep it only if it has the pinned hash."""
    if authority.root_url is None:
        return
    host = urlparse(authority.root_url).hostname or ""
    try:
        got = fetcher.fetch(authority.root_url, hosts=frozenset({host}), max_bytes=20_000)
    except FetchError as exc:
        raise AnchorError(f"the root for {authority.name} could not be fetched: {exc}") from None
    if hashlib.sha256(got.body).hexdigest() != authority.root_sha256:
        raise AnchorError(f"the root fetched for {authority.name} is not the pinned one")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{authority.name}.pem"
    part = target.with_name(target.name + ".part")
    try:
        part.write_bytes(got.body)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
