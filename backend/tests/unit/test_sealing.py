"""Sealing stored values (security review H1): AES-256-GCM under a key from the host's
variables, bound to where the value is stored."""

from __future__ import annotations

import pytest

from ontheclock.sealing import PREFIX, DataKey, SealError, is_sealed

SECRET = "made-up-data-key-0123456789-abcdefghijklmnop"


def test_a_sealed_value_opens_with_its_key_and_context() -> None:
    key = DataKey(SECRET)
    sealed = key.seal('{"season": "2026"}', "row 1")
    assert is_sealed(sealed)
    assert sealed.startswith(PREFIX)
    assert "2026" not in sealed
    assert key.open(sealed, "row 1") == '{"season": "2026"}'


def test_sealing_twice_gives_different_text() -> None:
    key = DataKey(SECRET)
    assert key.seal("same", "row") != key.seal("same", "row")


def test_another_key_or_another_row_cant_open_it() -> None:
    sealed = DataKey(SECRET).seal("secret draft", "row 1")
    with pytest.raises(SealError):
        DataKey(SECRET + "x").open(sealed, "row 1")
    with pytest.raises(SealError):
        DataKey(SECRET).open(sealed, "row 2")


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("plain json", "not a sealed value"),
        (PREFIX + "AAAAA", "not base64"),  # cut mid-character: bad padding
        (PREFIX + "!!!", "too short"),  # not the alphabet: dropped, nothing left
        (PREFIX + "AAAA", "too short"),
        (PREFIX, "too short"),
        (PREFIX + "A" * 16, "too short"),  # exactly a nonce, nothing sealed after it
        (PREFIX + "A" * 24, "can't open"),
    ],
)
def test_damaged_or_unsealed_values_are_refused(value: str, reason: str) -> None:
    """Each kind of damage is refused at its own check, with its own reason."""
    with pytest.raises(SealError, match=reason):
        DataKey(SECRET).open(value, "row")


def test_a_changed_byte_is_found() -> None:
    key = DataKey(SECRET)
    sealed = key.seal("secret draft", "row")
    flipped = sealed[:-2] + ("A" if sealed[-2] != "A" else "B") + sealed[-1]
    with pytest.raises(SealError):
        key.open(flipped, "row")


def test_short_secrets_are_refused_and_the_key_never_shows() -> None:
    with pytest.raises(ValueError, match="at least 32"):
        DataKey("short")
    with pytest.raises(ValueError, match="at least 32"):
        DataKey("k" * 31 + "  ")  # spaces around a secret don't count
    DataKey("k" * 32)  # exactly the shortest allowed
    assert SECRET not in repr(DataKey(SECRET))
