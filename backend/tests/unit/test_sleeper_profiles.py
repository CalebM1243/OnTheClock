"""Cross-league profiles: reading the other drafts of a draft's managers from Sleeper,
within the privacy rules (who may be looked up, when, and what is kept)."""

from __future__ import annotations

import logging
from asyncio import sleep as asyncio_sleep
from datetime import UTC, datetime, timedelta

import pytest

from ontheclock.adapters.errors import NotFoundError
from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.profiles import (
    CALLS_PER_DRAFT,
    OtherDrafts,
    ProfileLimits,
    load_other_drafts,
    not_allowed_reason,
)
from ontheclock.domain.enums import DraftStatus, LeagueKind, Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.priors import EvidenceKind
from tests.conftest import FakeSleeperAPI

SCENARIO = "league_snake_3rr"  # 12 teams, PPR superflex keeper league, 11 accounts
DRAFT = "1180000000000000101"
LEAGUE = "1180000000000000001"
NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
ME = "800000000000000009"  # the user we predict for
ANNA, BEN, CARA = "800000000000000001", "800000000000000002", "800000000000000003"
OPPONENTS = 10  # accounts in the draft other than ME


def user(n: int) -> str:
    return f"8000000000000000{n:02d}"


def other(n: int) -> str:
    """A draft id in some other league."""
    return f"7400000000000000{n:02d}"


@pytest.fixture
def fake(fake_sleeper: FakeSleeperAPI) -> FakeSleeperAPI:
    fake_sleeper.load_scenario(SCENARIO)
    return fake_sleeper


@pytest.fixture
async def context(fake: FakeSleeperAPI, sleeper_client: SleeperClient) -> DraftContext:
    loaded = await SleeperDraftSource(sleeper_client, DRAFT).load_context()
    fake.calls.clear()
    return loaded


async def read(client: SleeperClient, context: DraftContext, **kwargs: object) -> OtherDrafts:
    kwargs.setdefault("own_account", ME)
    kwargs.setdefault("now", NOW)
    return await load_other_drafts(client, context, **kwargs)  # type: ignore[arg-type]


def draft_calls(fake: FakeSleeperAPI) -> list[str]:
    return [call for call in fake.calls if call.startswith("/draft/")]


# ------------------------------------------------------------------ what is read


async def test_an_opponents_other_drafts_are_read(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    # Another keeper league with the same scoring: the same format as the live one.
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), season="2026", league_type=1)
    result = await read(sleeper_client, context)
    assert result.notes == ()
    assert result.managers_looked_up == OPPONENTS
    (past,) = result.drafts
    assert past.kind is EvidenceKind.SAME_FORMAT
    draft = past.draft
    assert (draft.season, draft.teams, draft.rounds) == ("2026", 12, 6)
    assert draft.is_complete
    assert draft.scoring_bucket == "ppr-sf"
    assert draft.league_kind is LeagueKind.KEEPER
    # Two seasons of lists for each of the ten opponents, then the draft, its league and
    # its picks.
    assert len(fake.calls) == result.calls == OPPONENTS * 2 + CALLS_PER_DRAFT
    assert fake.calls.count(f"/user/{ANNA}/drafts/nfl/2027") == 1
    assert fake.calls.count(f"/user/{ANNA}/drafts/nfl/2026") == 1


async def test_only_this_drafts_managers_keep_their_account(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """The strangers in the other league are not this draft's business: their ids are
    dropped, and so are the other league's own ids."""
    fake.add_other_draft({ANNA: 3, BEN: 7}, draft_id=other(1))
    (past,) = (await read(sleeper_client, context)).drafts
    assert {slot: who for slot, who in past.draft.team_managers.items() if who} == {
        3: ANNA,
        7: BEN,
    }
    assert past.draft.draft_hash == "other-1"
    assert past.draft.league_hash is None
    dumped = past.draft.model_dump_json()
    assert other(1) not in dumped
    assert "730000000000000001" not in dumped  # the other league
    assert '"66' not in dumped  # a stranger's account
    assert "Some Other League" not in dumped


async def test_the_user_and_excluded_accounts_are_never_looked_up(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ME: 1, ANNA: 3, BEN: 7, CARA: 9}, draft_id=other(1))
    result = await read(sleeper_client, context, exclude={BEN})
    assert result.managers_looked_up == OPPONENTS - 1
    assert not any(f"/user/{ME}/" in call for call in fake.calls)
    assert not any(f"/user/{BEN}/" in call for call in fake.calls)
    (past,) = result.drafts
    # Ben sat in a draft that was read for Anna and Cara. He is dropped from it too.
    kept = {who for who in past.draft.team_managers.values() if who}
    assert kept == {ME, ANNA, CARA}


async def test_a_draft_shared_by_several_managers_is_read_once(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3, BEN: 7, CARA: 9}, draft_id=other(1))
    result = await read(sleeper_client, context)
    assert len(result.drafts) == 1
    assert fake.calls.count(f"/draft/{other(1)}") == 1
    assert fake.calls.count(f"/draft/{other(1)}/picks") == 1


async def test_newest_drafts_first_up_to_the_limit_per_manager(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    for n, (season, day) in enumerate(
        [("2026", 5), ("2026", 25), ("2027", 3), ("2027", 9), ("2026", 15)], start=1
    ):
        fake.add_other_draft(
            {ANNA: 3}, draft_id=other(n), league_id=f"7300000000000000{n:02d}", season=season,
            day=day,
        )  # fmt: skip
    limits = ProfileLimits(drafts_per_manager=3)
    result = await read(sleeper_client, context, limits=limits)
    assert [(d.draft.season, d.draft.start_week) for d in result.drafts] == [
        ("2027", "2027-W32"),
        ("2027", "2027-W31"),
        ("2026", "2026-W35"),
    ]
    assert len(draft_calls(fake)) == 3 * 2
    one = await read(sleeper_client, context, limits=ProfileLimits(drafts_per_manager=1))
    assert [d.draft.start_week for d in one.drafts] == ["2027-W32"]


async def test_how_many_seasons_back_is_a_limit(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), season="2026")
    fake.add_other_draft({ANNA: 3}, draft_id=other(2), league_id="730000000000000002",
                         season="2025")  # fmt: skip
    assert len((await read(sleeper_client, context)).drafts) == 1
    assert not any("/nfl/2025" in call for call in fake.calls)
    three = await read(sleeper_client, context, limits=ProfileLimits(seasons=3))
    assert [d.draft.season for d in three.drafts] == ["2026", "2025"]
    fake.calls.clear()
    this_year = await read(sleeper_client, context, limits=ProfileLimits(seasons=1))
    assert this_year.drafts == ()
    assert all("/nfl/2027" in call for call in fake.calls)


# ----------------------------------------------------------------- how close it is


async def test_a_different_format_counts_as_one(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    add = fake.add_other_draft
    add({ANNA: 3}, draft_id=other(1), league_id="730000000000000001", day=30)
    add({ANNA: 3}, draft_id=other(2), league_id="730000000000000002", day=23, superflex=False)
    add({ANNA: 3}, draft_id=other(3), league_id="730000000000000003", day=16, rec=0.0)
    add({ANNA: 3}, draft_id=other(4), league_id="730000000000000004", day=9, best_ball=1,
        league_type=1)  # fmt: skip
    add({ANNA: 3}, draft_id=other(5), league_id="730000000000000005", day=2, league_type=1)
    result = await read(sleeper_client, context, limits=ProfileLimits(drafts_per_manager=5))
    found = [(d.draft.scoring_bucket, d.draft.league_kind.value, d.kind) for d in result.drafts]
    # The live league is a PPR superflex keeper league. Only the last draft has the
    # same format; a redraft, 1-QB, standard-scoring or best-ball league does not.
    assert found == [
        ("ppr-sf", "redraft", EvidenceKind.OTHER_FORMAT),
        ("ppr", "redraft", EvidenceKind.OTHER_FORMAT),
        ("std-sf", "redraft", EvidenceKind.OTHER_FORMAT),
        ("ppr-sf", "keeper", EvidenceKind.OTHER_FORMAT),  # best ball
        ("ppr-sf", "keeper", EvidenceKind.SAME_FORMAT),
    ]


async def test_a_draft_with_most_of_this_league_in_it_is_league_history(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """A league that was created afresh instead of renewed has no link to last year.
    Its managers' draft lists still lead to last year's draft."""
    together = {user(n): n for n in range(1, 7)}  # 6 of this draft's 11 accounts
    fake.add_other_draft(together, draft_id=other(1))
    fake.add_other_draft({user(7): 2, user(8): 5}, draft_id=other(2),
                         league_id="730000000000000002")  # fmt: skip
    result = await read(sleeper_client, context)
    kinds = {d.draft.draft_hash: d.kind for d in result.drafts}
    assert sorted(kinds.values()) == [EvidenceKind.LEAGUE, EvidenceKind.OTHER_FORMAT]


async def test_a_league_is_judged_against_everyone_in_it_not_only_those_we_may_read(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """With most of a league left out, two leaguemates who met in another league are
    still only that: not "half of this league was there"."""
    fake.add_other_draft({ANNA: 3, BEN: 7}, draft_id=other(1), league_type=1)
    everyone_else = {user(n) for n in range(3, 12)}
    result = await read(sleeper_client, context, exclude=everyone_else, own_account=None)
    (past,) = result.drafts
    assert {who for who in past.draft.team_managers.values() if who} == {ANNA, BEN}
    assert past.kind is EvidenceKind.SAME_FORMAT


# ------------------------------------------------------------------ what is left out


async def test_drafts_that_say_nothing_about_style_are_left_out(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    add = fake.add_other_draft
    add({ANNA: 3}, draft_id=other(1), league_id=None)  # a mock
    add({ANNA: 3}, draft_id=other(2), league_id="730000000000000002", draft_type="auction")
    add({ANNA: 3}, draft_id=other(3), league_id="730000000000000003", league_type=2)
    add({ANNA: 3}, draft_id=other(4), league_id="730000000000000004", scoring_type="dynasty_ppr")
    add({ANNA: 3}, draft_id=other(5), league_id="730000000000000005", status="drafting")
    add({ANNA: 3}, draft_id=other(6), league_id="730000000000000006", teams=6)
    add({ANNA: 3}, draft_id=other(7), league_id="730000000000000007", claimed=4)
    add({ANNA: 3}, draft_id=other(8), league_id="730000000000000008")
    fake.responses[f"/draft/{other(8)}/picks"] = {"not": "a list"}
    add({ANNA: 3}, draft_id=other(9), league_id="730000000000000009", day=1)  # the good one
    limits = ProfileLimits(drafts_per_manager=3, tries_per_manager=9)
    result = await read(sleeper_client, context, limits=limits)
    assert [d.draft.start_week for d in result.drafts] == ["2026-W31"]
    assert result.notes == (
        "other leagues, drafts left out: 1 auction, 2 dynasty, 1 mock, "
        "1 that could not be read, 1 with an unusual number of teams, "
        "1 with mostly unclaimed teams",
    )
    # The mock, the auction and the unfinished draft are ruled out from the list alone.
    read_drafts = {call.split("/")[2] for call in draft_calls(fake)}
    assert read_drafts == {other(n) for n in (3, 4, 6, 7, 8, 9)}
    # Nothing more than the draft itself is read for a draft that is ruled out by it.
    assert f"/draft/{other(6)}/picks" not in fake.calls
    assert f"/draft/{other(4)}/picks" not in fake.calls


async def test_this_draft_and_this_league_are_not_other_leagues(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    listing = f"/user/{ANNA}/drafts/nfl/2027"
    fake.responses[listing] = [
        {"draft_id": DRAFT, "league_id": LEAGUE, "type": "snake", "status": "complete"},
        {"draft_id": other(1), "league_id": LEAGUE, "type": "snake", "status": "complete"},
    ]
    fake.add_other_draft({ANNA: 3}, draft_id=other(2), league_id="730000000000000002")
    fake.add_other_draft({ANNA: 3}, draft_id=other(3), league_id="730000000000000003")
    result = await read(
        sleeper_client,
        context,
        skip_draft_ids={other(2)},  # the league-history reader already has these
        skip_league_ids={"730000000000000003"},
    )
    assert result.drafts == ()
    assert draft_calls(fake) == []


async def test_a_list_that_leaves_fields_out_is_checked_on_the_draft(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), listed=False)
    fake.add_other_draft({ANNA: 3}, draft_id=other(2), league_id="730000000000000002",
                         status="drafting", listed=False)  # fmt: skip
    fake.responses[f"/user/{ANNA}/drafts/nfl/2026"] = [
        {"draft_id": other(1), "league_id": "730000000000000001"},
        {"draft_id": other(2), "league_id": "730000000000000002"},
    ]
    result = await read(sleeper_client, context)
    assert len(result.drafts) == 1
    assert result.notes == ("other leagues, drafts left out: 1 unfinished",)
    assert f"/draft/{other(1)}/picks" in fake.calls
    assert f"/draft/{other(2)}/picks" not in fake.calls


async def test_a_draft_that_does_not_name_the_manager_is_left_out(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    path = f"/draft/{other(1)}"
    order = {u: s for u, s in fake.responses[path]["draft_order"].items() if u != ANNA}
    fake.responses[path] = fake.responses[path] | {"draft_order": order}
    result = await read(sleeper_client, context)
    assert result.drafts == ()
    assert result.notes == (
        "other leagues, drafts left out: 1 that does not say who drafted where",
    )


async def test_what_the_list_hides_is_caught_on_the_draft(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """The list names a league draft of an unknown type; the drafts turn out to be an
    auction and a mock."""
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), draft_type="auction", listed=False)
    fake.add_other_draft({ANNA: 3}, draft_id=other(2), league_id=None, listed=False)
    fake.responses[f"/user/{ANNA}/drafts/nfl/2026"] = [
        {"draft_id": other(1), "league_id": "730000000000000001", "status": "complete"},
        {"draft_id": other(2), "league_id": "730000000000000002", "status": "complete"},
    ]
    result = await read(sleeper_client, context)
    assert result.drafts == ()
    assert result.notes == ("other leagues, drafts left out: 1 auction, 1 mock",)
    assert not any(call.endswith("/picks") for call in fake.calls)


async def test_a_finished_draft_with_picks_missing_is_left_out(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), league_type=1)
    path = f"/draft/{other(1)}/picks"
    fake.responses[path] = fake.responses[path][:40]
    result = await read(sleeper_client, context)
    assert result.drafts == ()
    assert result.notes == (
        "other leagues, drafts left out: 1 of a kind the model was not trained on",
    )


async def test_a_league_that_is_gone_falls_back_on_the_draft_itself(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """Without the league, the format comes from the draft's own settings (scoring
    label and lineup), and a redraft league is assumed."""
    fake.add_other_draft({ANNA: 3}, draft_id=other(1), league_type=1)
    del fake.responses["/league/730000000000000001"]
    (past,) = (await read(sleeper_client, context)).drafts
    assert past.draft.league_kind is LeagueKind.REDRAFT
    assert past.draft.scoring_bucket == "ppr-sf"
    assert past.kind is EvidenceKind.OTHER_FORMAT  # the live league is a keeper league


async def test_a_list_that_cannot_be_read_is_skipped(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    fake.add_other_draft({BEN: 3}, draft_id=other(2), league_id="730000000000000002")
    fake.responses[f"/user/{ANNA}/drafts/nfl/2026"] = {"not": "a list"}
    result = await read(sleeper_client, context)
    assert [d.draft.team_managers[3] for d in result.drafts] == [BEN]
    assert result.notes == ("other leagues, drafts left out: 1 list that could not be read",)


async def test_a_season_that_is_not_a_year_reads_only_itself(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    odd = context.model_copy(update={"season": "2027-preseason"})
    await read(sleeper_client, odd)
    assert len(fake.calls) == OPPONENTS
    assert all(call.endswith("/drafts/nfl/2027-preseason") for call in fake.calls)


# ------------------------------------------------------------------------ bounds


async def test_unusable_drafts_do_not_use_up_the_whole_budget(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    """A manager with a long list of dynasty leagues: we stop after a few tries."""
    for n in range(1, 13):
        fake.add_other_draft({ANNA: 3}, draft_id=other(n), league_id=f"7300000000000000{n:02d}",
                             league_type=2, day=n)  # fmt: skip
    limits = ProfileLimits(drafts_per_manager=2, tries_per_manager=4)
    result = await read(sleeper_client, context, limits=limits)
    assert result.drafts == ()
    assert len({call.split("/")[2] for call in draft_calls(fake)}) == 4
    assert result.notes == ("other leagues, drafts left out: 4 dynasty",)


async def test_the_call_budget_is_never_exceeded(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    for n in range(1, 11):
        fake.add_other_draft({user(n if n < 9 else n + 1): 3}, draft_id=other(n),
                             league_id=f"7300000000000000{n:02d}")  # fmt: skip
    limits = ProfileLimits(max_calls=20 + 2 * CALLS_PER_DRAFT + 1)
    result = await read(sleeper_client, context, limits=limits)
    assert len(result.drafts) == 2
    assert len(fake.calls) == result.calls == 20 + 2 * CALLS_PER_DRAFT
    assert result.notes == (
        "other leagues: stopped early (the call budget for profiles was used up)",
    )
    # Too small even for the lists: the managers that fit are looked up, the rest noted.
    fake.calls.clear()
    tiny = await read(sleeper_client, context, limits=ProfileLimits(max_calls=9))
    assert tiny.managers_looked_up == 4
    assert len(fake.calls) == 8
    assert "other leagues: 6 managers not looked up (call budget)" in tiny.notes


async def test_sleeper_going_down_keeps_what_was_read(
    fake: FakeSleeperAPI, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    fake.add_other_draft({BEN: 3}, draft_id=other(2), league_id="730000000000000002")
    fake.add_other_draft({CARA: 3}, draft_id=other(3), league_id="730000000000000003")

    async def no_sleep(_: float) -> None:
        return None

    # One call at a time, so the order is fixed: the lists, then Anna's draft, Ben's...
    limits = ProfileLimits(concurrency=1)
    async with SleeperClient(sleep=no_sleep, backoff_seconds=0, max_attempts=1) as client:
        fake.broken[f"/draft/{other(2)}"] = 503
        partial = await read(client, context, limits=limits)
        assert [d.draft.team_managers[3] for d in partial.drafts] == [ANNA]
        assert partial.notes == ("other leagues: stopped early (Sleeper could not be reached)",)
        # Nothing more is asked once Sleeper is down: Cara's draft is never requested.
        assert fake.calls[-1] == f"/draft/{other(2)}"
        assert f"/draft/{other(3)}" not in fake.calls

        fake.calls.clear()
        fake.failures.extend([503] * 3)  # down from the first list on
        down = await read(client, context, limits=limits)
        assert down.drafts == ()
        assert down.notes == partial.notes
        assert len(fake.calls) == 1


async def test_a_slow_sleeper_is_cut_off(fake: FakeSleeperAPI, context: DraftContext) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    waited: list[float] = []

    async def slow(seconds: float) -> None:
        waited.append(seconds)
        await asyncio_sleep(0.05)

    fake.failures.extend([503] * 50)
    async with SleeperClient(sleep=slow, backoff_seconds=1, max_attempts=50) as client:
        result = await read(client, context, limits=ProfileLimits(max_seconds=0.2))
    assert result.drafts == ()
    assert result.notes == ("other leagues: stopped early (it took too long)",)
    assert waited


# ------------------------------------------------------------- when it is allowed


def test_profiles_are_only_for_a_real_draft_around_draft_time(context: DraftContext) -> None:
    assert context.status is DraftStatus.DRAFTING
    assert not_allowed_reason(context, NOW) is None
    assert (
        not_allowed_reason(context.model_copy(update={"status": DraftStatus.PAUSED}), NOW) is None
    )

    def reason(**changes: object) -> str | None:
        return not_allowed_reason(context.model_copy(update=changes), NOW)

    assert reason(status=DraftStatus.COMPLETE) == "the draft is over"
    assert reason(league_kind=LeagueKind.MOCK) == "mock drafts get no profiles"
    assert reason(league_id=None) == "mock drafts get no profiles"
    assert reason(league_kind=LeagueKind.DYNASTY) == "dynasty leagues are not supported yet"
    assert reason(platform=Platform.ESPN) == "only Sleeper lists a manager's other drafts"
    # Not started yet: only when it is scheduled, and close.
    soon, far = NOW + timedelta(days=6, hours=23), NOW + timedelta(days=7, minutes=1)
    assert reason(status=DraftStatus.PRE_DRAFT, start_time=soon) is None
    assert reason(status=DraftStatus.PRE_DRAFT, start_time=NOW - timedelta(hours=2)) is None
    assert (
        reason(status=DraftStatus.PRE_DRAFT, start_time=far) == "the draft is more than 7 days away"
    )
    assert (
        reason(status=DraftStatus.PRE_DRAFT, start_time=None) == "the draft has no start time yet"
    )
    limits = ProfileLimits(days_before_start=1)
    waiting = context.model_copy(update={"status": DraftStatus.PRE_DRAFT, "start_time": soon})
    assert not_allowed_reason(waiting, NOW, limits) == "the draft is more than 1 days away"


async def test_a_draft_that_may_not_get_profiles_costs_no_calls(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    over = context.model_copy(update={"status": DraftStatus.COMPLETE})
    result = await read(sleeper_client, over)
    assert result == OtherDrafts(notes=("other leagues not read: the draft is over",))
    assert fake.calls == []


async def test_nobody_to_look_up(
    fake: FakeSleeperAPI, sleeper_client: SleeperClient, context: DraftContext
) -> None:
    everyone = {m.user_id for m in context.managers if m.user_id}
    result = await read(sleeper_client, context, exclude=everyone - {ME})
    assert result.notes == ("other leagues not read: no manager account to look up",)
    assert fake.calls == []


# ------------------------------------------------------------------------ privacy


async def test_logs_and_notes_carry_no_ids(
    fake: FakeSleeperAPI, context: DraftContext, caplog: pytest.LogCaptureFixture
) -> None:
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    fake.responses[f"/draft/{other(1)}/picks"] = {"not": "a list"}
    fake.add_other_draft({BEN: 3}, draft_id=other(2), league_id="730000000000000002")
    del fake.responses[f"/draft/{other(2)}"]

    async def no_sleep(_: float) -> None:
        return None

    # A client that was NOT told to redact, and every logger wide open (httpx writes
    # each request's URL at INFO): the reader must not depend on its caller for this.
    caplog.set_level(logging.DEBUG, logger="httpx")  # the app quiets it; undo that here
    with caplog.at_level(logging.DEBUG):
        async with SleeperClient(sleep=no_sleep, backoff_seconds=0) as client:
            result = await read(client, context)
            fake.failures.extend([500] * 10)
            down = await read(client, context)
    assert result.notes == ("other leagues, drafts left out: 2 that could not be read",)
    assert down.notes == ("other leagues: stopped early (Sleeper could not be reached)",)
    text = caplog.text + " ".join(result.notes + down.notes)
    assert "could not be read" in caplog.text
    assert "HTTP Request: GET" in caplog.text  # httpx's lines are in what was checked
    assert "retry 1/" in caplog.text  # and so are the client's retry warnings
    for secret in (ANNA, BEN, other(1), other(2), "730000000000000001", "80000000", "73000000"):
        assert secret not in text


async def test_the_redaction_is_over_when_the_reader_returns(
    fake: FakeSleeperAPI, context: DraftContext, sleeper_client: SleeperClient
) -> None:
    """The live draft's own polling keeps its normal error messages."""
    fake.add_other_draft({ANNA: 3}, draft_id=other(1))
    await read(sleeper_client, context)
    with pytest.raises(NotFoundError, match="/draft/1234567890"):
        await sleeper_client.get_draft("1234567890")


@pytest.mark.parametrize(
    "changes",
    [
        {"seasons": 0},
        {"seasons": 4},
        {"drafts_per_manager": 0},
        {"drafts_per_manager": 5, "tries_per_manager": 4},
        {"tries_per_manager": 21},
        {"max_calls": 0},
        {"max_seconds": 0},
        {"concurrency": 0},
        {"days_before_start": -1},
        {"min_claimed_share": 1.5},
    ],
)
def test_limits_are_validated(changes: dict[str, float]) -> None:
    with pytest.raises(ValueError, match=r"must be|need|>="):
        ProfileLimits(**changes)  # type: ignore[arg-type]
