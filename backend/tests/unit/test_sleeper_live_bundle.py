"""The Sleeper mock test's rehearsal (tests/sleeper_live/bundle.py): the recorded snake
mock in snake order, and the recorded auction's sales as the picks Sleeper's API lists,
both read by the server's own Sleeper adapter."""

from __future__ import annotations

from collections import Counter

from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperPick
from tests.sleeper_live.bundle import bundle


def test_the_snake_is_the_whole_recorded_mock_in_snake_order() -> None:
    snake = bundle()["snake"]
    draft = SleeperDraft.model_validate(snake["draft"])
    picks = [SleeperPick.model_validate(p) for p in snake["picks"]]
    teams, rounds = draft.settings.teams, draft.settings.rounds
    assert draft.status == "pre_draft"
    assert [p.pick_no for p in picks] == list(range(1, teams * rounds + 1))
    for pick in picks:
        index = (pick.pick_no - 1) % teams + 1
        assert pick.draft_slot == (index if pick.round % 2 else teams + 1 - index)
    ours = [p for p in picks if p.draft_slot == snake["mySlot"]]
    assert len(ours) == rounds
    assert {p.picked_by for p in ours} == {snake["myUser"]}


def test_the_auction_spends_every_teams_budget_on_a_full_roster() -> None:
    auction = bundle()["auction"]
    draft = SleeperDraft.model_validate(auction["draft"])
    picks = [SleeperPick.model_validate(p) for p in auction["picks"]]
    assert draft.type == "auction"
    teams, rounds = draft.settings.teams, draft.settings.rounds
    assert len(picks) == teams * rounds
    assert len({p.player_id for p in picks}) == len(picks)
    assert Counter(p.draft_slot for p in picks) == dict.fromkeys(range(1, teams + 1), rounds)
    spent = Counter[int]()
    for raw in auction["picks"]:
        amount = raw["metadata"]["amount"]
        assert isinstance(amount, str)  # as Sleeper sends it
        spent[raw["draft_slot"]] += int(amount)
    assert max(spent.values()) <= 200
    projected = {row["player_id"] for row in auction["projections"]["2026"]}
    assert {p.player_id for p in picks} <= projected
    ours = [raw for raw in auction["picks"] if raw["draft_slot"] == auction["mySlot"]]
    assert {raw["picked_by"] for raw in ours} == {auction["myUser"]}
