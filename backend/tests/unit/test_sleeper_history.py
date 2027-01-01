"""Reading a Sleeper league's earlier drafts through ``previous_league_id``."""

from __future__ import annotations

import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper import SleeperClient
from ontheclock.adapters.sleeper.history import MAX_SEASONS, load_league_history
from ontheclock.domain.enums import DraftType, LeagueKind
from tests.conftest import FakeSleeperAPI, load_sleeper

SCENARIO = "league_snake_3rr"
LEAGUE = "1180000000000000001"
LAST_YEAR = "1050000000000000001"  # the fixture league's previous_league_id
TWO_BACK = "920000000000000001"
THREE_BACK = "810000000000000001"


@pytest.fixture
def fake(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.load_scenario(SCENARIO)
    return fake_sleeper


async def test_last_seasons_draft_is_read_with_account_ids(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    history = await load_league_history(sleeper_client, LEAGUE)
    assert history.notes == ()
    (draft,) = history.drafts
    assert (draft.season, draft.teams, draft.rounds) == ("2026", 12, 6)
    assert draft.draft_type is DraftType.SNAKE
    assert draft.league_kind is LeagueKind.KEEPER
    assert draft.is_complete
    assert len(draft.picks) == 72
    # Managers are the accounts in that draft's order: the key the live draft matches on.
    order = load_sleeper(SCENARIO, "draft")["draft_order"]
    assert draft.team_managers == {
        slot: next((user for user, s in order.items() if s == slot), None) for slot in range(1, 13)
    }
    assert draft.team_managers[6] is None  # the team nobody owned
    # One call for the current league, four for the season, and one for the rosters
    # because the order doesn't name every team (a full order needs none).
    assert len(fake.calls) == 6
    assert fake.calls.count(f"/league/{LAST_YEAR}/rosters") == 1


async def test_the_chain_is_followed_newest_first_and_bounded(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026", previous_league_id=TWO_BACK)
    fake.add_past_season(SCENARIO, league_id=TWO_BACK, season="2025", previous_league_id=THREE_BACK)
    fake.add_past_season(SCENARIO, league_id=THREE_BACK, season="2024")
    history = await load_league_history(sleeper_client, LEAGUE)
    assert [d.season for d in history.drafts] == ["2026", "2025", "2024"]

    fake.calls.clear()
    two = await load_league_history(sleeper_client, LEAGUE, max_seasons=2)
    assert [d.season for d in two.drafts] == ["2026", "2025"]
    assert len(fake.calls) == 1 + 2 * 5
    assert not any(THREE_BACK in call for call in fake.calls)


async def test_a_league_that_links_to_itself_or_in_a_circle_ends(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026", previous_league_id=TWO_BACK)
    fake.add_past_season(SCENARIO, league_id=TWO_BACK, season="2025", previous_league_id=LEAGUE)
    history = await load_league_history(sleeper_client, LEAGUE, max_seasons=MAX_SEASONS)
    assert [d.season for d in history.drafts] == ["2026", "2025"]

    fake.responses[f"/league/{LEAGUE}"] = fake.responses[f"/league/{LEAGUE}"] | {
        "previous_league_id": LEAGUE
    }
    assert (await load_league_history(sleeper_client, LEAGUE)).drafts == ()


@pytest.mark.parametrize("previous", [None, "0", ""])
async def test_a_new_league_has_no_history(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, previous: str | None
) -> None:
    fake.responses[f"/league/{LEAGUE}"] = fake.responses[f"/league/{LEAGUE}"] | {
        "previous_league_id": previous
    }
    history = await load_league_history(sleeper_client, LEAGUE)
    assert (history.drafts, history.notes) == ((), ())
    assert len(fake.calls) == 1


async def test_a_broken_link_is_noted_not_raised(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    history = await load_league_history(sleeper_client, LEAGUE)  # last year's league is gone
    assert history.drafts == ()
    assert history.notes == ("an earlier season of this league could not be found",)
    missing = await load_league_history(sleeper_client, "424242")
    assert missing.notes == ("league 424242 was not found",)


async def test_a_season_without_a_finished_draft_is_skipped(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(
        SCENARIO,
        league_id=LAST_YEAR,
        season="2026",
        previous_league_id=TWO_BACK,
        status="pre_draft",
    )
    fake.add_past_season(SCENARIO, league_id=TWO_BACK, season="2025")
    history = await load_league_history(sleeper_client, LEAGUE)
    assert [d.season for d in history.drafts] == ["2025"]
    assert history.notes == ("2026: no finished draft",)


async def test_the_main_draft_of_a_season_is_chosen(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """A season with a short supplemental draft listed first: the full draft is used."""
    main = fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    full = fake.responses[f"/draft/{main}"]
    extra = full | {"draft_id": "777", "settings": full["settings"] | {"rounds": 2}}
    unfinished = full | {"draft_id": "778", "status": "drafting"}
    fake.responses[f"/league/{LAST_YEAR}/drafts"] = [extra, unfinished, full]
    history = await load_league_history(sleeper_client, LEAGUE)
    assert history.drafts[0].draft_hash == main
    assert history.drafts[0].rounds == 6


async def test_a_longer_draft_nobody_picked_in_is_passed_over(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """A draft set up and never held is "complete" with no picks: the real one is used."""
    main = fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    full = fake.responses[f"/draft/{main}"]
    empty = full | {"draft_id": "777", "settings": full["settings"] | {"rounds": 20}}
    fake.responses[f"/league/{LAST_YEAR}/drafts"] = [empty, full]
    fake.responses["/draft/777"] = empty
    fake.responses["/draft/777/picks"] = []
    (draft,) = (await load_league_history(sleeper_client, LEAGUE)).drafts
    assert draft.draft_hash == main
    assert len(draft.picks) == 72

    fake.responses[f"/league/{LAST_YEAR}/drafts"] = [empty]
    history = await load_league_history(sleeper_client, LEAGUE)
    assert (history.drafts, history.notes) == ((), ("2026: no finished draft",))


async def test_a_draft_without_an_order_takes_its_managers_from_the_rosters(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    draft_id = fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    fake.responses[f"/draft/{draft_id}"] = fake.responses[f"/draft/{draft_id}"] | {
        "draft_order": None
    }
    history = await load_league_history(sleeper_client, LEAGUE)
    (draft,) = history.drafts
    slot_to_roster = load_sleeper(SCENARIO, "draft")["slot_to_roster_id"]
    owner = {r["roster_id"]: r["owner_id"] for r in load_sleeper(SCENARIO, "rosters")}
    assert draft.team_managers == {slot: owner[slot_to_roster[str(slot)]] for slot in range(1, 13)}
    assert f"/league/{LAST_YEAR}/rosters" in fake.calls


async def test_managers_who_changed_seats_keep_their_own_picks(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    """Last year everyone sat one seat over. Each account's picks are the ones made
    from the seat it had then, whatever seat it has now."""
    now = load_sleeper(SCENARIO, "draft")["draft_order"]
    then = {user: slot % 12 + 1 for user, slot in now.items()}
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026", draft_order=then)
    (draft,) = (await load_league_history(sleeper_client, LEAGUE)).drafts
    for user, slot in then.items():
        assert draft.team_managers[slot] == user
    assert draft.team_managers != {
        slot: next((u for u, s in now.items() if s == slot), None) for slot in range(1, 13)
    }


async def test_a_season_that_cannot_be_read_is_noted_without_its_details(
    fake: FakeSleeperAPI,
    sleeper_client: SleeperClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    draft_id = fake.add_past_season(
        SCENARIO, league_id=LAST_YEAR, season="2026", previous_league_id=TWO_BACK
    )
    fake.add_past_season(SCENARIO, league_id=TWO_BACK, season="2025")
    fake.responses[f"/draft/{draft_id}/picks"] = [
        {"pick_no": "x", "picked_by": "800000000000000009"}
    ]
    with caplog.at_level("WARNING"):
        history = await load_league_history(sleeper_client, LEAGUE)
    assert [d.season for d in history.drafts] == ["2025"]  # the older season still counts
    assert history.notes == ("2026: the draft could not be read",)
    assert "800000000000000009" not in caplog.text  # no account id in the log
    assert "season 2026 could not be read (UnexpectedPayloadError)" in caplog.text


async def test_sleeper_being_down_is_raised_for_the_caller_to_report(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    fake.failures.extend([503] * 3)
    with pytest.raises(PlatformUnavailableError):
        await load_league_history(sleeper_client, LEAGUE)


@pytest.mark.parametrize("seasons", [0, -1, MAX_SEASONS + 1])
async def test_the_number_of_seasons_is_bounded(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, seasons: int
) -> None:
    with pytest.raises(ValueError, match="max_seasons must be in 1"):
        await load_league_history(sleeper_client, LEAGUE, max_seasons=seasons)
    assert fake.calls == []


async def test_the_own_season_counts_once_its_draft_is_finished(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient
) -> None:
    fake.add_past_season(SCENARIO, league_id=LAST_YEAR, season="2026")
    # The league's own draft is still going: nothing of it, and no note about it.
    history = await load_league_history(sleeper_client, LEAGUE, include_own=True)
    assert ([d.season for d in history.drafts], history.notes) == (["2026"], ())
    # Finished (as in the off-season, before next season's league exists): it comes first.
    own = load_sleeper(SCENARIO, "draft")
    fake.responses[f"/league/{LEAGUE}/drafts"] = [own | {"status": "complete"}]
    history = await load_league_history(sleeper_client, LEAGUE, include_own=True)
    assert [d.season for d in history.drafts] == [own["season"], "2026"]
    one = await load_league_history(sleeper_client, LEAGUE, include_own=True, max_seasons=1)
    assert [d.season for d in one.drafts] == [own["season"]]
    # Without asking, the own season is never read.
    assert [d.season for d in (await load_league_history(sleeper_client, LEAGUE)).drafts] == [
        "2026"
    ]
