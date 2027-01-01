"""Web Push: the RFC 8291 example byte for byte, the signature, which addresses are
accepted and what each answer of a push service means."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from ontheclock.alerts_push import webpush
from ontheclock.alerts_push.webpush import (
    MAX_PAYLOAD,
    Delivery,
    PushError,
    Sender,
    Subscription,
    VapidKey,
    allowed_endpoint,
    b64,
    declared,
    encrypt,
    unb64,
)

# RFC 8291, section 5 and appendix A.
PLAIN = b"When I grow up, I want to be a watermelon"
AS_PRIVATE = "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"
UA_PUBLIC = (
    "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
)
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
SALT = "DGv6ra1nlYgDCS1FRnbzlw"
BODY = (
    "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6"
    "TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy"
    "4a-fN"
)
ENDPOINT = "https://web.push.apple.com/QPx-private-device-token"


def _subscription(endpoint: str = ENDPOINT) -> Subscription:
    return Subscription.checked(endpoint, UA_PUBLIC, AUTH)


def test_encryption_matches_the_rfc_8291_example() -> None:
    sender = ec.derive_private_key(int.from_bytes(unb64(AS_PRIVATE), "big"), ec.SECP256R1())
    assert b64(encrypt(PLAIN, _subscription(), sender=sender, salt=unb64(SALT))) == BODY


def test_every_message_has_its_own_salt_and_key() -> None:
    one, two = encrypt(PLAIN, _subscription()), encrypt(PLAIN, _subscription())
    assert one[:16] != two[:16]
    assert one[21:86] != two[21:86]


def test_a_message_too_long_to_deliver_is_refused() -> None:
    with pytest.raises(ValueError, match="won't be delivered"):
        encrypt(b"x" * 3001, _subscription())


@pytest.mark.parametrize(
    "url",
    [
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://web.push.apple.com/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://wns2-by3p.notify.windows.com/w/?token=abc",
        "https://web.push.apple.com:443/abc",
    ],
)
def test_the_browsers_push_services_are_accepted(url: str) -> None:
    assert allowed_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://web.push.apple.com/abc",
        "https://example.com/abc",
        "https://push.apple.com/abc",
        "https://.push.apple.com.example.com/abc",
        "https://evilpush.apple.com/abc",
        "https://fcm.googleapis.com.example.com/abc",
        "https://storage.googleapis.com/abc",
        "https://user@web.push.apple.com/abc",
        "https://web.push.apple.com:8443/abc",
        "https://web.push.apple.com:99999/abc",
        "https://127.0.0.1/abc",
        "https://example.com\\@web.push.apple.com/abc",
        "https://web.push.apple.com/a b",
        "https://web.push.apple.com/" + "a" * 1100,
        "https://[::1/abc",
        "https://evil.example\\.push.apple.com/abc",
        "https://example.com%2f.push.apple.com/abc",
        "https://user%40evil.push.apple.com/abc",
        "",
    ],
)
def test_no_other_address_is_accepted(url: str) -> None:
    assert not allowed_endpoint(url)
    with pytest.raises(PushError):
        Subscription.checked(url, UA_PUBLIC, AUTH)


@pytest.mark.parametrize(
    ("p256dh", "auth"),
    [
        ("!!!", AUTH),
        (UA_PUBLIC[:-4], AUTH),
        (b64(b"\x04" + b"\x01" * 64), AUTH),
        (UA_PUBLIC, b64(b"short")),
        (UA_PUBLIC, "a b"),
        (UA_PUBLIC, "a"),
    ],
)
def test_keys_of_the_wrong_shape_are_refused(p256dh: str, auth: str) -> None:
    with pytest.raises(PushError):
        Subscription.checked(ENDPOINT, p256dh, auth)


def test_a_subscription_never_shows_itself() -> None:
    assert "private-device-token" not in repr(_subscription())


def test_the_signature_names_the_push_service_and_checks_against_the_public_key() -> None:
    key = VapidKey.new()
    header = key.authorization(ENDPOINT, "https://example.test", now=1000.0)
    assert header.startswith("vapid t=")
    token, public = header.removeprefix("vapid t=").split(", k=")
    assert public == key.public
    head, claims, signature = token.split(".")
    assert json.loads(unb64(head)) == {"typ": "JWT", "alg": "ES256"}
    assert json.loads(unb64(claims)) == {
        "aud": "https://web.push.apple.com",
        "exp": 1000 + 12 * 3600,
        "sub": "https://example.test",
    }
    raw = unb64(signature)
    verifier = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(public))
    verifier.verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
        f"{head}.{claims}".encode(),
        ec.ECDSA(hashes.SHA256()),
    )


def test_a_key_read_back_is_the_same_key() -> None:
    key = VapidKey.new()
    assert VapidKey.from_bytes(key.to_bytes()).public == key.public
    assert "VapidKey" in repr(key)


def _send(handler: httpx.MockTransport, subscription: Subscription | None = None) -> Delivery:
    async def run() -> Delivery:
        async with httpx.AsyncClient(transport=handler) as client:
            sender = Sender(VapidKey.new(), "https://example.test", client=client)
            return await sender.send(subscription or _subscription(), b"{}", ttl=600)

    return asyncio.run(run())


def test_what_is_sent_to_the_push_service() -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(201)

    assert _send(httpx.MockTransport(handle)) is Delivery.SENT
    [request] = seen
    assert str(request.url) == ENDPOINT
    assert request.headers["TTL"] == "600"
    assert request.headers["Urgency"] == "high"
    assert request.headers["Content-Encoding"] == "aes128gcm"
    assert request.headers["Authorization"].startswith("vapid t=")


@pytest.mark.parametrize(
    ("status", "outcome"),
    [
        (200, Delivery.SENT),
        (404, Delivery.GONE),
        (410, Delivery.GONE),
        (301, Delivery.FAILED),
        (429, Delivery.FAILED),
        (500, Delivery.FAILED),
    ],
)
def test_what_each_answer_means(status: int, outcome: Delivery) -> None:
    reply = httpx.Response(status, headers={"Location": "https://example.com/"})
    assert _send(httpx.MockTransport(lambda _: reply)) is outcome


def test_a_redirect_is_not_followed_even_by_a_client_that_would() -> None:
    asked: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if str(request.url) == ENDPOINT:
            return httpx.Response(307, headers={"Location": "https://example.com/"})
        return httpx.Response(201)

    async def run() -> Delivery:
        transport = httpx.MockTransport(handle)
        async with httpx.AsyncClient(transport=transport, follow_redirects=True) as client:
            sender = Sender(VapidKey.new(), "https://example.test", client=client)
            return await sender.send(_subscription(), b"{}", ttl=600)

    assert asyncio.run(run()) is Delivery.FAILED
    assert asked == [ENDPOINT]


def test_a_network_failure_is_logged_without_the_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no route to {request.url}", request=request)

    with caplog.at_level(logging.DEBUG, logger="ontheclock"):
        assert _send(httpx.MockTransport(fail)) is Delivery.FAILED
        assert _send(httpx.MockTransport(lambda _: httpx.Response(500))) is Delivery.FAILED
    assert "ConnectError" in caplog.text
    assert "private-device-token" not in caplog.text


def test_an_address_outside_the_list_is_never_requested() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise AssertionError("asked")

    outside = Subscription("https://example.com/x", UA_PUBLIC, AUTH)
    assert _send(httpx.MockTransport(fail), outside) is Delivery.GONE
    broken = Subscription(ENDPOINT, "!!", AUTH)
    assert _send(httpx.MockTransport(fail), broken) is Delivery.GONE


# --- The standard ("declarative") form, issue #1924 ---------------------------------------

ORIGIN = "https://handcuff.example"
MESSAGE = {
    "title": "Fix your lineup by 1:00 PM",
    "body": "Zé Hervé is out.",
    "url": "/app/league/#lineup",
    "tag": "kickoff-1-2",
    "until": 1800000000,
    "thread": "kickoff-1-a",
    "replaces": True,
}


def _raw(message: object) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode()


def test_the_standard_form_goes_beside_the_old_fields() -> None:
    told = json.loads(declared(_raw(MESSAGE), ORIGIN))
    assert {name: told[name] for name in MESSAGE} == MESSAGE
    assert told["web_push"] == 8030
    assert told["mutable"] is True
    assert told["notification"] == {
        "title": MESSAGE["title"],
        "body": "Zé Hervé is out.",
        "tag": "kickoff-1-2",
        "navigate": "https://handcuff.example/app/league/#lineup",
        "data": {
            "url": "/app/league/#lineup",
            "until": 1800000000,
            "thread": "kickoff-1-a",
            "replaces": True,
        },
    }


@pytest.mark.parametrize("origin", [None, "", "http://localhost:8000"])
def test_without_an_https_address_the_message_is_as_before(origin: str | None) -> None:
    assert declared(_raw(MESSAGE), origin) == _raw(MESSAGE)


@pytest.mark.parametrize(
    "payload",
    [
        b"not json",
        b"[1]",
        b"{}",
        _raw({**MESSAGE, "title": ""}),
        _raw({**MESSAGE, "url": "https://example.com/"}),
        _raw({**MESSAGE, "url": "//example.com/"}),
        _raw({**MESSAGE, "url": None}),
    ],
)
def test_what_has_no_title_or_page_of_ours_is_left_alone(payload: bytes) -> None:
    assert declared(payload, ORIGIN) == payload


def test_a_message_too_long_to_say_twice_goes_once_and_whole() -> None:
    fits = {**MESSAGE, "body": "é" * 500}
    assert "notification" in json.loads(declared(_raw(fits), ORIGIN))
    long = _raw({**MESSAGE, "body": "é" * 900})
    assert len(long) <= MAX_PAYLOAD
    assert declared(long, ORIGIN) == long


def test_twelve_lines_about_long_names_still_carry_both_forms() -> None:
    line = f"{'N' * 40} is out. Start {'M' * 25} (+18.4)."
    body = "\n".join([line] * 12)
    assert "notification" in json.loads(declared(_raw({**MESSAGE, "body": body}), ORIGIN))


def test_the_sender_gives_every_message_the_standard_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sealed: list[bytes] = []

    def keep(plain: bytes, subscription: Subscription) -> bytes:
        sealed.append(plain)
        return b"sealed"

    monkeypatch.setattr(webpush, "encrypt", keep)

    async def run() -> None:
        transport = httpx.MockTransport(lambda _: httpx.Response(201))
        async with httpx.AsyncClient(transport=transport) as client:
            sender = Sender(VapidKey.new(), "https://example.test", client=client, origin=ORIGIN)
            await sender.send(_subscription(), _raw(MESSAGE), ttl=60)

    asyncio.run(run())
    assert [json.loads(plain)["web_push"] for plain in sealed] == [8030]


def test_nothing_pushes_to_a_phone_except_through_the_sender() -> None:
    """One door: whatever is encrypted for a phone went through ``Sender.send``."""
    package = Path(webpush.__file__).parents[1]
    others = [p for p in package.rglob("*.py") if p != Path(webpush.__file__)]
    assert len(others) > 100
    for path in others:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\baes128gcm\b|webpush import [^)]*\bencrypt\b", text), path
