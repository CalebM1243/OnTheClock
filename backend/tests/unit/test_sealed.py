"""The sealed final-test drafts (``ontheclock.sealed``)."""

from __future__ import annotations

from dataclasses import dataclass

from ontheclock import sealed


@dataclass(frozen=True)
class Draft:
    draft_hash: str


def place(draft_hash: str) -> str:
    draft = Draft(draft_hash)
    if sealed.in_tune_part(draft):
        return "tune"
    return "sealed" if sealed.is_sealed(draft) else "test"


def test_a_draft_keeps_its_place_for_good() -> None:
    # Pinned: these places were set when the seal was made (2026-12-12). A change to the
    # hash, the salts or the shares would quietly unseal drafts that were sealed.
    expected = {
        "d0": "test", "d1": "sealed", "d2": "tune", "d3": "sealed", "d4": "tune",
        "d5": "sealed", "d6": "tune", "d7": "test", "d8": "test", "d9": "test",
        "d10": "tune", "d11": "sealed",
    }  # fmt: skip
    assert {h: place(h) for h in expected} == expected


def test_the_shares_come_out_as_documented() -> None:
    places = [place(f"draft-{n}") for n in range(20_000)]
    tune = places.count("tune") / len(places)
    seal = places.count("sealed") / len(places)
    assert abs(tune - sealed.TUNE_SHARE) < 0.015
    assert abs(seal - (1 - sealed.TUNE_SHARE) * sealed.SEAL_SHARE) < 0.015


def test_the_tune_part_is_never_sealed() -> None:
    for n in range(5_000):
        draft = Draft(f"x{n}")
        assert not (sealed.in_tune_part(draft) and sealed.is_sealed(draft))


def test_2026_leagues_outside_the_tune_part_are_shut() -> None:
    # Pinned before the 2026 leagues were crawled (docs/IN_SEASON_TEST_2026.md).
    names = [f"d{n}" for n in range(12)]
    shut = {n for n in names if sealed.is_shut("2026", n)}
    assert shut == set(names) - {"d2", "d4", "d6", "d10"}
    assert not any(sealed.is_shut("2025", n) for n in names)


def test_seven_in_ten_2026_leagues_are_shut() -> None:
    shut = sum(sealed.is_shut("2026", f"league-{n}") for n in range(20_000))
    assert abs(shut / 20_000 - 0.7) < 0.015
