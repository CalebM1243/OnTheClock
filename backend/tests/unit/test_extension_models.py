"""Every request body the browser extension sends ignores fields it doesn't know.

The extension and the server are updated apart, so a newer extension may send fields
this server doesn't know yet. A model that forbids them answers 422 and the page stays
empty (12-16: the trades card, when the extension was newer than the server). A new
extension request model must be an ``ExtensionModel``, and so must every model in it.
"""

from __future__ import annotations

import types
import typing
from collections.abc import Iterator

import pytest
from pydantic import BaseModel

from ontheclock.adapters.espn.history import EspnPastSeason
from ontheclock.api.espn import FrameBatch, StartFeed
from ontheclock.api.scouting import EspnScoutingSnapshot
from ontheclock.api.sleeper import SayPresence
from ontheclock.domain.models import DomainModel, ExtensionModel
from ontheclock.practice.espn import EspnPracticeSnapshot
from ontheclock.transactions.espn import EspnHistorySnapshot
from ontheclock.waivers.espn import EspnWaiverSnapshot

SENT_BY_THE_EXTENSION: tuple[type[BaseModel], ...] = (
    StartFeed,  # POST /espn/feeds
    FrameBatch,  # POST /espn/feeds/{id}/frames
    SayPresence,  # PUT .../presence (ESPN and Sleeper)
    EspnHistorySnapshot,  # POST /espn/leagues/{id}/transactions
    EspnWaiverSnapshot,  # POST /espn/leagues/{id}/waivers
    EspnPracticeSnapshot,  # POST /espn/leagues/{id}/practice
    EspnScoutingSnapshot,  # POST /espn/leagues/{id}/scouting
)


def _models_in(annotation: object) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
        return
    for arg in typing.get_args(annotation):
        yield from _models_in(arg)
    if isinstance(annotation, types.UnionType):
        for arg in annotation.__args__:
            yield from _models_in(arg)


def _all_models(root: type[BaseModel]) -> set[type[BaseModel]]:
    seen: set[type[BaseModel]] = set()
    todo = [root]
    while todo:
        model = todo.pop()
        if model in seen:
            continue
        seen.add(model)
        for field in model.model_fields.values():
            todo.extend(_models_in(field.annotation))
    return seen


@pytest.mark.parametrize("root", SENT_BY_THE_EXTENSION, ids=lambda m: m.__name__)
def test_every_model_the_extension_sends_ignores_unknown_fields(root: type[BaseModel]) -> None:
    models = _all_models(root)
    assert root in models
    forbidding = sorted(m.__name__ for m in models if m.model_config.get("extra") == "forbid")
    assert forbidding == [], f"refuse fields a newer extension may add: {forbidding}"


def test_the_walk_reaches_nested_models() -> None:
    # The checker itself: it finds the models inside lists, unions and optional fields.
    found = {m.__name__ for m in _all_models(EspnHistorySnapshot)}
    assert {"HistoryWeek", "HistoryTeamWeek", "HistoryMove", "HistorySide"} <= found
    assert EspnPastSeason in _all_models(StartFeed)


def test_an_extension_model_is_still_camel_case_and_frozen() -> None:
    config = ExtensionModel.model_config
    assert config.get("extra") == "ignore"
    for key in ("frozen", "alias_generator", "validate_by_name", "serialize_by_alias"):
        assert config.get(key) == DomainModel.model_config.get(key)
