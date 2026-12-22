"""A timestamp authority for tests: signs real RFC 3161 answers with throwaway keys.

Built with ``cryptography`` and the DER helpers of :mod:`ontheclock.news.anchor`, so tests
can make good answers and each kind of bad one (changed content, wrong key, expired or
unfit certificate, wrong root).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from ontheclock.news.anchor import _integer, _tlv

SHA256 = bytes.fromhex("0609608648016503040201")
SHA384 = bytes.fromhex("0609608648016503040202")
SHA1 = bytes.fromhex("06052b0e03021a")
ECDSA_SHA256 = bytes.fromhex("06082a8648ce3d040302")
ECDSA_SHA384 = bytes.fromhex("06082a8648ce3d040303")
RSA_ENCRYPTION = bytes.fromhex("06092a864886f70d010101")
TST_INFO = bytes.fromhex("060b2a864886f70d0109100104")
SIGNED_DATA = bytes.fromhex("06092a864886f70d010702")
CONTENT_TYPE = bytes.fromhex("06092a864886f70d010903")
MESSAGE_DIGEST = bytes.fromhex("06092a864886f70d010904")
LONG_AGO = datetime(2020, 1, 1, tzinfo=UTC)
LONG_AFTER = datetime(2040, 1, 1, tzinfo=UTC)


PrivateKey = ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey


def _name(common: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common)])


def make_certificate(
    subject: str,
    key: PrivateKey | ed25519.Ed25519PrivateKey,
    issuer: str,
    signing_key: PrivateKey,
    *,
    ca: bool,
    timestamping: bool = False,
    not_before: datetime = LONG_AGO,
    not_after: datetime = LONG_AFTER,
    serial: int = 1,
    usage_oid: x509.ObjectIdentifier = ExtendedKeyUsageOID.TIME_STAMPING,
) -> x509.Certificate:
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(_name(issuer))
        .public_key(key.public_key())
        .serial_number(serial)
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if timestamping:
        usage = x509.ExtendedKeyUsage([usage_oid])
        builder = builder.add_extension(usage, critical=True)
    return builder.sign(signing_key, hashes.SHA256())  # the certificate's own signature


def pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("ascii")).hexdigest()


class FakeTsa:
    """A root, a timestamping certificate under it, and the key that signs answers."""

    def __init__(
        self,
        *,
        name: str = "Test",
        signer_not_before: datetime = LONG_AGO,
        signer_not_after: datetime = LONG_AFTER,
        timestamping: bool = True,
        intermediate: bool = False,
        intermediates: int = 0,
        root_not_after: datetime = LONG_AFTER,
        usage_oid: x509.ObjectIdentifier = ExtendedKeyUsageOID.TIME_STAMPING,
        use_rsa: bool = False,
        sha384: bool = False,
    ) -> None:
        self.use_rsa, self.sha384 = use_rsa, sha384
        self.root_key = ec.generate_private_key(ec.SECP256R1())
        self.root = make_certificate(
            f"{name} Root", self.root_key, f"{name} Root", self.root_key, ca=True,
            not_after=root_not_after,
        )  # fmt: skip
        self.key: PrivateKey = (
            rsa.generate_private_key(65537, 2048)
            if use_rsa
            else ec.generate_private_key(ec.SECP256R1())
        )
        parent_key, parent_name = self.root_key, f"{name} Root"
        self.chain: list[x509.Certificate] = []
        for number in range(intermediates + int(intermediate)):
            middle_key = ec.generate_private_key(ec.SECP256R1())
            middle_name = f"{name} Issuing {number}"
            middle = make_certificate(
                middle_name, middle_key, parent_name, parent_key, ca=True, serial=5 + number
            )
            self.chain.append(middle)
            parent_key, parent_name = middle_key, middle_name
        self.signer = make_certificate(
            f"{name} Signer",
            self.key,
            parent_name,
            parent_key,
            ca=False,
            timestamping=timestamping,
            not_before=signer_not_before,
            not_after=signer_not_after,
            serial=42,
            usage_oid=usage_oid,
        )
        self.root_pem = pem(self.root)
        self.root_sha256 = sha256_text(self.root_pem)

    def tst_info(self, imprint: bytes, nonce: int | None, when: datetime) -> bytes:
        stamp = _tlv(0x18, when.astimezone(UTC).strftime("%Y%m%d%H%M%SZ").encode())
        info = _tlv(0x02, b"\x01") + _tlv(0x06, b"\x2a\x03\x04\x01")
        info += _tlv(0x30, _tlv(0x30, SHA256 + b"\x05\x00") + _tlv(0x04, imprint))
        info += _tlv(0x02, b"\x07") + stamp
        if nonce is not None:
            info += _tlv(0x02, _integer(nonce))
        return _tlv(0x30, info)

    def answer(
        self,
        imprint: bytes,
        nonce: int | None,
        when: datetime,
        *,
        status: int = 0,
        include_certs: bool = True,
        digest_of: bytes | None = None,
        key: PrivateKey | None = None,
        content_type: bytes = TST_INFO,
        extra_attrs: bytes = b"",
        sid_serial: int | None = None,
        digest_oid: bytes | None = None,
        signature_oid: bytes | None = None,
    ) -> bytes:
        """A signed ``TimeStampResp``. The options make each kind of bad one: another
        content's digest, another key, a wrong content type, extra signed attributes (raw
        DER), a signer identifier that names another certificate, other algorithm OIDs."""
        tst = self.tst_info(imprint, nonce, when)
        algo = hashes.SHA384() if self.sha384 else hashes.SHA256()
        digest = hashlib.new(algo.name, digest_of or tst).digest()
        attrs = _tlv(0x30, CONTENT_TYPE + _tlv(0x31, content_type))
        attrs += _tlv(0x30, MESSAGE_DIGEST + _tlv(0x31, _tlv(0x04, digest))) + extra_attrs
        signer_key = key or self.key
        signed_attrs = _tlv(0x31, attrs)
        if isinstance(signer_key, rsa.RSAPrivateKey):
            signature = signer_key.sign(signed_attrs, padding.PKCS1v15(), algo)
            default_signature_oid = RSA_ENCRYPTION
        else:
            signature = signer_key.sign(signed_attrs, ec.ECDSA(algo))
            default_signature_oid = ECDSA_SHA384 if self.sha384 else ECDSA_SHA256
        digest_alg = digest_oid or (SHA384 if self.sha384 else SHA256)
        serial = self.signer.serial_number if sid_serial is None else sid_serial
        sid = _tlv(0x30, self.signer.issuer.public_bytes() + _tlv(0x02, _integer(serial)))
        signer_info = _tlv(
            0x30,
            _tlv(0x02, b"\x01")
            + sid
            + _tlv(0x30, digest_alg + b"\x05\x00")
            + _tlv(0xA0, attrs)
            + _tlv(0x30, signature_oid or default_signature_oid)
            + _tlv(0x04, signature),
        )
        der = serialization.Encoding.DER
        certs = b"".join(c.public_bytes(der) for c in [self.signer, *self.chain])
        signed = _tlv(0x02, b"\x03") + _tlv(0x31, _tlv(0x30, digest_alg + b"\x05\x00"))
        signed += _tlv(0x30, TST_INFO + _tlv(0xA0, _tlv(0x04, tst)))
        if include_certs:
            signed += _tlv(0xA0, certs)
        signed += _tlv(0x31, signer_info)
        token = _tlv(0x30, SIGNED_DATA + _tlv(0xA0, _tlv(0x30, signed)))
        code = status.to_bytes(1, "big", signed=True)
        return _tlv(0x30, _tlv(0x30, _tlv(0x02, code)) + token)


def hour_before(when: datetime) -> datetime:
    return when - timedelta(hours=1)
