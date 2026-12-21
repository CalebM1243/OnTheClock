"""Possible bug (edge case) in ontheclock.practice.drafts.PracticeDrafts.create.

The module docstring says the registry "holds at most ``max_drafts`` drafts and
``per_client`` per client (a new one past that replaces the client's oldest)". But
``create`` checks ``len(self._drafts) >= max_drafts`` BEFORE ``_replace_oldest``: when the
registry is full and the asking client is at its own per-client limit, the new draft is
refused (TooManyPracticeDraftsError -> HTTP 503) even though replacing that client's oldest
draft would keep the registry at its limit. E.g. per_client=1, max_drafts=1: a client can
never start a second practice draft until the first expires or is deleted, though with
per_client=1, max_drafts=2 the same request replaces the first.
In production (60 / 2) this bites only when the server is full, which is exactly when the
person most likely already holds drafts.
"""

from __future__ import annotations

import pytest

from ontheclock.practice.drafts import (
    PracticeDrafts,
    PracticeLimits,
    TooManyPracticeDraftsError,
)
from ontheclock.practice.league import PracticeSettings
from ontheclock.prediction.live import LivePredictor
from ontheclock.sessions.predictions import PredictionLimits, PredictionService
from tests.prediction_helpers import follower, make_table


async def test_a_full_registry_still_replaces_the_clients_own_oldest_draft() -> None:
    table = make_table(300, key="2027/ppr")
    service = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )
    held = PracticeDrafts(
        service, None, season=lambda: "2027", seed=7,
        limits=PracticeLimits(per_client=1, max_drafts=1),
    )  # fmt: skip
    settings = PracticeSettings(teams=4, bench=6, slot=2)
    first = await held.create(settings, owner=None, client="c")
    second = await held.create(settings, owner=None, client="c")  # raises today
    assert held.get(first.draft_id) is None
    assert held.get(second.draft_id) is second


async def test_a_full_registry_still_refuses_a_client_with_no_draft_of_its_own() -> None:
    table = make_table(300, key="2027/ppr")
    service = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )
    held = PracticeDrafts(
        service, None, season=lambda: "2027", seed=7,
        limits=PracticeLimits(per_client=1, max_drafts=1),
    )  # fmt: skip
    settings = PracticeSettings(teams=4, bench=6, slot=2)
    first = await held.create(settings, owner=None, client="c")
    with pytest.raises(TooManyPracticeDraftsError):
        await held.create(settings, owner=None, client="other")  # nothing of its own to replace
    assert held.get(first.draft_id) is first


async def test_a_full_registry_evicts_only_the_askers_own_oldest_draft() -> None:
    table = make_table(300, key="2027/ppr")
    service = PredictionService(
        lambda _c: LivePredictor(follower(6.0), table, runs=50, max_rounds=None, team_range=None),
        PredictionLimits(runs=50, workers=1),
    )
    held = PracticeDrafts(
        service, None, season=lambda: "2027", seed=7,
        limits=PracticeLimits(per_client=1, max_drafts=2),
    )  # fmt: skip
    settings = PracticeSettings(teams=4, bench=6, slot=2)
    mine = await held.create(settings, owner=None, client="c")
    theirs = await held.create(settings, owner=None, client="d")  # the registry is now full
    newer = await held.create(settings, owner=None, client="c")
    assert held.get(mine.draft_id) is None
    assert held.get(theirs.draft_id) is theirs
    assert held.get(newer.draft_id) is newer
