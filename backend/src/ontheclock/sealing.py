"""Encryption at rest for what the server keeps about people (security review H1).

Imported league drafts (:mod:`ontheclock.imports`) live in a file on the host's volume.
Their ids are keyed hashes, but the drafts themselves (who took whom, the league's
settings) and the hashes are still worth protecting from anyone who gets a copy of the
volume or a backup of it. So each stored value is sealed with AES-256-GCM under a key
that is **never on the volume**: it comes from the host's variables
(``ONTHECLOCK_DATA_KEY``), so a copy of the disk alone opens nothing.

* The key is derived from the variable with SHA-256 under a fixed label, so any long
  random text works (``ontheclock admin new-secret`` makes one). Losing the variable
  loses what was sealed with it; that is the point.
* Each value gets a fresh 96-bit nonce and is bound to where it is stored (``context``,
  e.g. the row's account, league and season), so a sealed value copied to another row
  does not open there.
* A sealed value is text: ``v1:`` and the URL-safe base64 of nonce + ciphertext + tag.
  Anything without the prefix is not sealed (written before sealing was turned on).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "v1:"
NONCE_BYTES = 12
MIN_SECRET_LENGTH = 32
"""``secrets.token_urlsafe(32)`` gives 43 characters; shorter is refused."""
_LABEL = b"ontheclock data key v1\n"
_TAG_LABEL = b"ontheclock data tag v1\n"


class SealError(ValueError):
    """A sealed value that can't be opened: the wrong key, or it was changed."""


class DataKey:
    """The key that seals stored values. Never logged or shown (its ``repr`` says
    nothing about it)."""

    __slots__ = ("_aead", "_tag_key")

    def __init__(self, secret: str) -> None:
        secret = secret.strip()
        if len(secret) < MIN_SECRET_LENGTH:
            raise ValueError(f"the data key must be at least {MIN_SECRET_LENGTH} characters")
        self._aead = AESGCM(hashlib.sha256(_LABEL + secret.encode()).digest())
        self._tag_key = hashlib.sha256(_TAG_LABEL + secret.encode()).digest()

    def __repr__(self) -> str:
        return "DataKey(...)"

    def seal(self, plain: str, context: str) -> str:
        nonce = secrets.token_bytes(NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, plain.encode(), context.encode())
        return PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode()

    def tag(self, text: str) -> str:
        """A keyed hash of ``text``: finds a row by a value the file must not show."""
        return hmac.new(self._tag_key, text.encode(), hashlib.sha256).hexdigest()

    def seal_bytes(self, plain: bytes, context: str) -> bytes:
        """:meth:`seal` for a large value: nonce + ciphertext + tag, not text."""
        nonce = secrets.token_bytes(NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, plain, context.encode())

    def open_bytes(self, value: bytes, context: str) -> bytes:
        try:
            return self._aead.decrypt(value[:NONCE_BYTES], value[NONCE_BYTES:], context.encode())
        except (InvalidTag, ValueError):
            raise SealError("a sealed value that this key can't open") from None

    def open(self, value: str, context: str) -> str:
        if not is_sealed(value):
            raise SealError("not a sealed value")
        try:
            raw = base64.urlsafe_b64decode(value[len(PREFIX) :].encode())
        except (binascii.Error, ValueError):
            raise SealError("a sealed value that is not base64") from None
        if len(raw) <= NONCE_BYTES:
            raise SealError("a sealed value that is too short")
        try:
            plain = self._aead.decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], context.encode())
        except InvalidTag:
            raise SealError("a sealed value that this key can't open") from None
        return plain.decode()


def is_sealed(value: str) -> bool:
    return value.startswith(PREFIX)
