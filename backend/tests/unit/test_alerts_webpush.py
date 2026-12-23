"""Web Push: the RFC 8291 example byte for byte, the signature, which addresses are
accepted and what each answer of a push service means."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from ontheclock.alerts_push.webpush import (
    Delivery,
    PushError,
    Sender,
    Subscription,
    VapidKey,
    allowed_endpoint,
    b64,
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
