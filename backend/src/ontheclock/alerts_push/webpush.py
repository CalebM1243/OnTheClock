"""Web Push: encrypting a notification for one browser (RFC 8291), signing the request
with the server's own key (RFC 8292) and sending it.

Written on ``cryptography`` and ``httpx``, which the server already has: the two steps
are short, the RFC 8291 example checks the encryption byte for byte, and ``pywebpush``
would add ``aiohttp``, ``requests`` and three more packages to the image.

A push address is a secret (whoever holds it, with its keys, can notify that phone) and
it names the person's device, so **no address is ever logged**, and only the addresses
of the browser makers' own services are accepted: the server must not be made to send
requests anywhere else.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger(__name__)

PUSH_HOSTS = ("fcm.googleapis.com",)
"""Chrome's push service, named exactly."""
PUSH_DOMAINS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
"""Apple's, Firefox's and Edge's, which use a host of their own per region."""
MAX_ENDPOINT_LENGTH = 1024
SEND_SECONDS = 5.0
RECORD_SIZE = 4096
MAX_PAYLOAD = 3000
"""Push services take about 4 KB; a notification is a few hundred bytes."""
DECLARATIVE = 8030
"""What marks a message a browser can show by itself (W3C Push API, "declarative")."""
_KEPT = ("url", "until", "thread", "replaces")
"""What our worker needs from a message it is only given as a notification."""
TOKEN_SECONDS = 12 * 3600
"""How long a signature is good for (RFC 8292 allows a day)."""
_PATH = re.compile(r"[!-~]*")


class PushError(ValueError):
    """A subscription that can't be used."""


def allowed_endpoint(url: str) -> bool:
    """Whether ``url`` is an https address of one of the browser makers' push services."""
    if len(url) > MAX_ENDPOINT_LENGTH or _PATH.fullmatch(url) is None or "\\" in url:
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname
    if parts.scheme != "https" or host is None or port not in (None, 443):
        return False
    # A host name has neither: parsers disagree about what an encoded "/" or "@" ends.
    if "@" in parts.netloc or "%" in parts.netloc:
        return False
    return host in PUSH_HOSTS or any(host.endswith(d) and host != d for d in PUSH_DOMAINS)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*={0,2}", text):
        raise PushError("not base64url")
    stripped = text.rstrip("=")
    try:
        return base64.urlsafe_b64decode(stripped + "=" * (-len(stripped) % 4))
    except (binascii.Error, ValueError):
        raise PushError("not base64url") from None


def _public(point: bytes) -> ec.EllipticCurvePublicKey:
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except ValueError:
        raise PushError("not a P-256 public key") from None


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


@dataclass(frozen=True)
class Subscription:
    """What a browser gives when it agrees to be notified."""

    endpoint: str = field(repr=False)
    p256dh: str = field(repr=False)
    auth: str = field(repr=False)

    @classmethod
    def checked(cls, endpoint: str, p256dh: str, auth: str) -> Subscription:
        """Refuses an address outside the push services and keys of the wrong shape."""
        if not allowed_endpoint(endpoint):
            raise PushError("that isn't an address of a browser's push service")
        point = unb64(p256dh)
        if len(point) != 65:
            raise PushError("the browser's key has the wrong length")
        _public(point)
        if len(unb64(auth)) != 16:
            raise PushError("the browser's secret has the wrong length")
        return cls(endpoint, p256dh, auth)


def declared(payload: bytes, origin: str | None) -> bytes:
    """``payload`` with the standard form beside its own fields, which Safari (iOS 18.4
    on) can show, and open, even when our service worker is gone. It goes unchanged when
    our https ``origin`` isn't known, when it lacks a title or a page of ours to open, or
    when saying the text twice would make it too long: text is never cut."""
    if origin is None or not origin.startswith("https://"):
        return payload
    try:
        message = json.loads(payload)
    except ValueError:
        return payload
    if not isinstance(message, dict):
        return payload
    title, url = message.get("title"), message.get("url")
    if not title or not isinstance(url, str) or not url.startswith("/") or url.startswith("//"):
        return payload
    notification = {
        "title": title,
        "body": message.get("body", ""),
        "tag": message.get("tag", ""),
        "navigate": origin + url,
        "data": {name: message[name] for name in _KEPT if name in message},
    }
    both = {**message, "web_push": DECLARATIVE, "mutable": True, "notification": notification}
    whole = json.dumps(both, ensure_ascii=False, separators=(",", ":")).encode()
    return whole if len(whole) <= MAX_PAYLOAD else payload


def _expand(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(
    plain: bytes,
    subscription: Subscription,
    *,
    sender: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """The request body (``Content-Encoding: aes128gcm``) only that browser can read.
    ``sender`` and ``salt`` are new for every message; a test passes the RFC's."""
    if len(plain) > MAX_PAYLOAD:
        raise ValueError("a notification this long won't be delivered")
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    salt = os.urandom(16) if salt is None else salt
    browser = unb64(subscription.p256dh)
    mine = _point(sender.public_key())
    shared = sender.exchange(ec.ECDH(), _public(browser))
    keying = _expand(shared, unb64(subscription.auth), b"WebPush: info\0" + browser + mine, 32)
    key = _expand(keying, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _expand(keying, salt, b"Content-Encoding: nonce\0", 12)
    # One record, so it ends with the last-record delimiter.
    sealed = AESGCM(key).encrypt(nonce, plain + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(mine)]) + mine + sealed


class VapidKey:
    """The server's own signing key: a browser only accepts pushes signed with the key
    it subscribed to."""

    def __init__(self, key: ec.EllipticCurvePrivateKey) -> None:
        self._key = key
        self.public = b64(_point(key.public_key()))
        """What a browser is given to subscribe with."""

    @classmethod
    def new(cls) -> VapidKey:
        return cls(ec.generate_private_key(ec.SECP256R1()))

    @classmethod
    def from_bytes(cls, raw: bytes) -> VapidKey:
        return cls(ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1()))

    def to_bytes(self) -> bytes:
        return self._key.private_numbers().private_value.to_bytes(32, "big")

    def __repr__(self) -> str:
        return "VapidKey(...)"

    def authorization(self, endpoint: str, subject: str, now: float) -> str:
        parts = urlsplit(endpoint)
        head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
        claims = {
            "aud": f"{parts.scheme}://{parts.hostname}",
            "exp": int(now) + TOKEN_SECONDS,
            "sub": subject,
        }
        signed = f"{head}.{b64(json.dumps(claims).encode())}"
        der = self._key.sign(signed.encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        signature = b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={signed}.{signature}, k={self.public}"


class Delivery(StrEnum):
    SENT = "sent"
    GONE = "gone"
    """The browser dropped the subscription: forget it."""
    FAILED = "failed"


class Sender:
    def __init__(
        self,
        key: VapidKey,
        subject: str,
        *,
        client: httpx.AsyncClient,
        clock: Callable[[], float] = time.time,
        origin: str | None = None,
    ) -> None:
        """``subject``: who sends, an https or mailto address (push services require
        one). ``client`` must not follow redirects. ``origin``: the https address of
        this server, which the standard form of a message needs (:func:`declared`)."""
        self.key = key
        self._subject = subject
        self._client = client
        self._clock = clock
        self._origin = origin

    async def send(self, subscription: Subscription, payload: bytes, *, ttl: int) -> Delivery:
        """``ttl``: seconds the push service may hold it for a phone that is off. Every
        message leaves through here, so each gets the standard form too."""
        # Checked again here: nothing read from a file is sent anywhere else.
        if not allowed_endpoint(subscription.endpoint):
            return Delivery.GONE
        try:
            body = encrypt(declared(payload, self._origin), subscription)
            headers = {
                "Authorization": self.key.authorization(
                    subscription.endpoint, self._subject, self._clock()
                ),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(max(0, ttl)),
                "Urgency": "high",
            }
            response = await self._client.post(
                subscription.endpoint,
                content=body,
                headers=headers,
                timeout=SEND_SECONDS,
                follow_redirects=False,
            )
        except PushError:
            return Delivery.GONE
        except (httpx.HTTPError, TimeoutError) as exc:
            # The exception's text can hold the address: only its type is written.
            log.warning("phone alert not sent (%s)", type(exc).__name__)
            return Delivery.FAILED
        if response.status_code in (404, 410):
            return Delivery.GONE
        if 200 <= response.status_code < 300:
            return Delivery.SENT
        log.warning("phone alert refused by the push service (status %d)", response.status_code)
        return Delivery.FAILED
