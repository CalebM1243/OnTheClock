"""The bytes the try-draft routes hand out, made once when a pack is loaded or made.

Only the boards, the endings and the few facts about the numbers go in. What is kept
for signing in (:class:`~ontheclock.trydraft.pack.Kept`) and which models made the pack
never leave the server."""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass

from ontheclock.domain.models import DomainModel
from ontheclock.trydraft.pack import Kept, Pack


@dataclass(frozen=True)
class Body:
    plain: bytes
    gzipped: bytes


@dataclass(frozen=True)
class Answers:
    pack_id: str
    first: Body
    by_path: dict[str, Body]
    """Every board but the first, and every ending, by its path."""
    kept: Kept
    """For going on with the draft after signing in. Never sent."""


def _body(value: object) -> Body:
    plain = json.dumps(value, separators=(",", ":")).encode()
    return Body(plain, gzip.compress(plain, compresslevel=9))


def _dumped(model: DomainModel) -> object:
    return model.model_dump(mode="json")


def answers_of(pack: Pack) -> Answers:
    by_path = {path: _body(_dumped(board)) for path, board in pack.boards.items() if path}
    by_path |= {path: _body(_dumped(ending)) for path, ending in pack.endings.items()}
    first = {
        "pack": pack.id,
        "numbersFrom": None if pack.numbers_date is None else pack.numbers_date.isoformat(),
        "standsIn": pack.stands_in,
        "board": _dumped(pack.boards[""]),
    }
    return Answers(pack.id, _body(first), by_path, pack.kept)
