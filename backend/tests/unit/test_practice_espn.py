"""ESPN leagues for practice drafts: kept per caller, made into a practice draft."""

from __future__ import annotations

import random

import pytest

from ontheclock.domain.enums import DraftType, Platform, RosterSlot
from ontheclock.practice.espn import (
    KEEP_SECONDS,
    MAX_LEAGUES_PER_CALLER,
    EspnPracticeLeagues,
    EspnPracticeSnapshot,
    espn_facts,
    espn_practice_context,
)
from ontheclock.practice.league import YOU, LeagueNotUsableError, PracticeSettings
from tests.espn_helpers import PICK_ORDER, PPR_SCORING, TEAM_IDS, espn_league


def snapshot(team: int = 3, **league: object) -> EspnPracticeSnapshot:
    return EspnPracticeSnapshot.model_validate(
        {"season": 2026, "teamId": team, "league": espn_league(**league)}  # type: ignore[arg-type]
    )


def test_leagues_are_kept_per_caller_newest_first_and_bounded() -> None:
    store = EspnPracticeLeagues(lambda: 0.0)
    store.put("a", "1", snapshot())
    store.put("a", "2", snapshot())
    store.put("b", "3", snapshot())
    assert [k.league_id for k in store.leagues("a")] == ["2", "1"]
    assert [k.league_id for k in store.leagues("b")] == ["3"]
    assert store.get("a", "3") is None
    for n in range(MAX_LEAGUES_PER_CALLER + 2):
        store.put("a", str(100 + n), snapshot())
    assert store.count("a") == MAX_LEAGUES_PER_CALLER
    assert store.forget("a") == MAX_LEAGUES_PER_CALLER
    assert store.leagues("a") == []
    assert store.forget("a") == 0


def test_a_league_not_sent_again_is_forgotten() -> None:
    now = [0.0]
    store = EspnPracticeLeagues(lambda: now[0])
    store.put("a", "1", snapshot())
    now[0] = KEEP_SECONDS - 1
    assert store.get("a", "1") is not None
    now[0] = KEEP_SECONDS
    assert store.get("a", "1") is None
    assert store.leagues("a") == []


def kept(team: int = 3, **league: object):  # type: ignore[no-untyped-def]
    store = EspnPracticeLeagues(lambda: 0.0)
    return store.put("a", "424242", snapshot(team, **league))


def test_the_league_becomes_a_practice_draft_with_its_order_and_names() -> None:
    context = espn_practice_context(
        kept(),
        draft_id="practice-" + "0" * 32,
        season="2027",
        rng=random.Random(1),  # noqa: S311
    )
    assert context.platform is Platform.SLEEPER  # drafted with Sleeper's players
    assert context.league_id is None
    assert context.settings.teams == len(TEAM_IDS)
    assert context.settings.draft_type is DraftType.SNAKE
    assert [context.slot_to_manager_id[s] for s in range(1, 11)] == [str(t) for t in PICK_ORDER]
    me = context.manager("3")
    assert me.display_name == YOU
    others = [m for m in context.managers if m.platform_id != "3"]
    assert all(m.display_name and m.display_name != YOU for m in others)
    assert all(m.user_id is None and m.has_account is None for m in context.managers)
    assert context.roster.size > 10


def test_a_league_with_no_order_yet_gets_a_random_one() -> None:
    orders = {
        tuple(
            espn_practice_context(
                kept(pick_order=[]),
                draft_id="practice-x",
                season="2027",
                rng=random.Random(s),  # noqa: S311
            ).slot_to_manager_id.values()
        )
        for s in range(5)
    }
    assert len(orders) > 1
    assert all(sorted(order) == sorted(str(t) for t in TEAM_IDS) for order in orders)


def test_an_auction_league_practices_as_an_auction() -> None:
    context = espn_practice_context(
        kept(draft_type="AUCTION"),
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
    )
    assert context.settings.draft_type is DraftType.AUCTION
    assert context.settings.auction_budget == 200


@pytest.mark.parametrize(
    ("team", "league", "reason"),
    [
        (99, {}, "your team"),
        (3, {"draft_type": "WEIRD"}, "couldn't read this league"),
        (3, {"draft_type": "LINEAR"}, "snake drafts and auctions"),
        (1, {"teams": [1, 2, 3]}, "teams"),
    ],
)
def test_leagues_that_cant_be_practiced_say_why(
    team: int, league: dict[str, object], reason: str
) -> None:
    with pytest.raises(LeagueNotUsableError, match=reason):
        espn_practice_context(
            kept(team, **league),
            draft_id="practice-x",
            season="2027",
            rng=random.Random(1),  # noqa: S311
        )


def test_a_league_that_drafts_in_person_practices_as_a_snake() -> None:
    context = espn_practice_context(
        kept(draft_type="OFFLINE"),
        draft_id="practice-x",
        season="2027",
        rng=random.Random(1),  # noqa: S311
    )
    assert context.settings.draft_type is DraftType.SNAKE


def test_settings_name_one_league_at_a_time() -> None:
    with pytest.raises(ValueError, match="one league"):
        PracticeSettings(sleeper_league="1", espn_league="2", team="1")
    assert PracticeSettings(espn_league="424242", slot=None).espn_league == "424242"


def scored(stat_id: int, points: float) -> list[dict[str, object]]:
    return [{**i, "points": points} if i["statId"] == stat_id else i for i in PPR_SCORING]


def test_the_facts_are_the_persons_spot_scoring_and_lineup() -> None:
    facts = espn_facts(kept(team=3))
    assert facts.draft_slot == PICK_ORDER.index(3) + 1
    assert (facts.scoring, facts.pass_td, facts.te_premium) == ("ppr", 4, 0.0)
    assert facts.slots[RosterSlot.QB] == 1
    assert facts.slots[RosterSlot.BENCH] == 7
    assert facts.budget is None


@pytest.mark.parametrize(
    ("points", "label"), [(0.0, "std"), (0.5, "half"), (1.0, "ppr"), (0.75, None), (2.0, None)]
)
def test_scoring_is_named_only_when_it_is_exactly_one_of_the_three(
    points: float, label: str | None
) -> None:
    assert espn_facts(kept(scoring=scored(53, points))).scoring == label


@pytest.mark.parametrize(("points", "known"), [(4.0, 4), (6.0, 6), (5.0, None)])
def test_a_passing_touchdown_is_four_or_six_or_not_known(points: float, known: int | None) -> None:
    assert espn_facts(kept(scoring=scored(4, points))).pass_td == known


@pytest.mark.parametrize("order", [[], PICK_ORDER[:-1], [*PICK_ORDER[:-1], PICK_ORDER[0]]])
def test_a_partial_or_repeated_order_is_not_a_draft_spot(order: list[int]) -> None:
    assert espn_facts(kept(pick_order=order)).draft_slot is None


def test_an_auction_has_a_budget_and_no_spot() -> None:
    facts = espn_facts(kept(draft_type="AUCTION"))
    assert (facts.draft_slot, facts.budget) == (None, 200)


def test_a_league_that_drafts_in_person_still_has_its_spot() -> None:
    assert espn_facts(kept(draft_type="OFFLINE")).draft_slot == PICK_ORDER.index(3) + 1


def test_a_league_that_cant_be_read_has_no_facts() -> None:
    facts = espn_facts(kept(lineup={}))
    assert facts.draft_slot is None
    assert facts.scoring is None
    assert facts.slots == {}
