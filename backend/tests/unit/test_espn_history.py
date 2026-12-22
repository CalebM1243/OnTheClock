"""A private ESPN league's earlier seasons: read by the extension, sent with the feed,
turned into starting styles for the managers who drafted in them."""

from __future__ import annotations

import asyncio
import copy
import time
from pathlib import Path
from typing import Any

import pytest

from ontheclock.adapters.espn.history import (
    MAX_PAST_SEASONS,
    EspnPastSeason,
    past_drafts,
    past_season_draft,
)
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import DraftType, LeagueKind, Platform
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.privacy import ExclusionList
from ontheclock.sessions.history import (
    EspnHistory,
    HistorySettings,
    PlatformHistory,
    Starts,
    no_history,
)
from ontheclock.sessions.predictions import ModelStore
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import (
    PICK_ORDER,
    espn_league,
    espn_past_season,
    owner_key,
    past_picks,
    whole_list,
)
from tests.prediction_helpers import add_adp_season, write_sleeper_models
from tests.unit.test_api_espn import FEEDS, espn_api, start_body

LEAGUE = "424242"


def sleeper_index_payload() -> dict[str, Any]:
    """ESPN ids 7000+i are Sleeper's 5000+i, the players the test models know."""
    return {
        str(5000 + i): {
            "full_name": f"Player {5000 + i}",
            "position": "WR",
            "team": "DET",
            "espn_id": 7000 + i,
        }
        for i in range(300)
    }


@pytest.fixture
def index() -> SleeperIndex:
    return SleeperIndex.from_payload(sleeper_index_payload())


def past(season: str = "2026", **league: Any) -> EspnPastSeason:
    return EspnPastSeason.model_validate(espn_past_season(season, **league))


# ------------------------------------------------------------------- conversion


def test_a_past_season_becomes_a_corpus_draft_keyed_by_owner(index: SleeperIndex) -> None:
    draft = past_season_draft(past(), index, league_id=LEAGUE)
    assert (draft.platform, draft.season, draft.teams, draft.rounds) == ("espn", "2026", 10, 16)
    assert (draft.draft_type, draft.league_kind) == (DraftType.SNAKE, LeagueKind.REDRAFT)
    assert draft.is_complete
    assert draft.ppr == 1.0
    assert not draft.superflex
    # Slot = the team's column in round one; the manager is the team's owner key.
    assert draft.team_managers == {
        slot: owner_key(team) for slot, team in enumerate(PICK_ORDER, start=1)
    }
    first, second_round_first = draft.picks[0], draft.picks[10]
    assert (first.pick_no, first.team, first.player_id) == (1, 1, "5001")
    # Snake: the last column picks first in round two.
    assert (second_round_first.round, second_round_first.team) == (2, 10)
    assert {p.player_id for p in draft.picks} == {str(5000 + n) for n in range(1, 161)}


def test_a_traded_pick_counts_for_the_team_that_made_it(index: SleeperIndex) -> None:
    season = espn_past_season()
    # Pick 3 (team 11's column) was made by team 5 (column 1).
    season["league"]["draftDetail"]["picks"][2]["teamId"] = 5
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert draft.picks[2].team == 1


def test_players_sleeper_does_not_know_stay_espn_ids() -> None:
    draft = past_season_draft(past(), None, league_id=LEAGUE)
    # Without Sleeper's list they are matched by name, and these names are made up.
    assert draft.picks[0].player_id == "espn:7001"


def test_keepers_are_marked(index: SleeperIndex) -> None:
    season = espn_past_season(keeper_count=1)
    season["league"]["draftDetail"]["picks"][0]["keeper"] = True
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert draft.league_kind is LeagueKind.KEEPER
    assert [p.is_keeper for p in draft.picks[:2]] == [True, False]


def test_the_order_falls_back_on_the_listed_pick_order(index: SleeperIndex) -> None:
    season = espn_past_season()
    picks = season["league"]["draftDetail"]["picks"]
    season["league"]["draftDetail"]["picks"] = [p for p in picks if p["roundId"] != 1]
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert draft.team_managers[1] == owner_key(PICK_ORDER[0])
    assert not draft.is_complete  # so it won't be used, but it was read


def test_picks_out_of_order_and_without_rounds_are_read_by_pick_number(
    index: SleeperIndex,
) -> None:
    whole = past_season_draft(past(), index, league_id=LEAGUE)
    season = espn_past_season()
    picks = season["league"]["draftDetail"]["picks"]
    for pick in picks[1:]:  # round 1's first pick keeps its round: the order is read
        pick.pop("roundId")
    season["league"]["draftDetail"]["picks"] = list(reversed(picks))
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert [(p.pick_no, p.round, p.team) for p in draft.picks] == [
        (p.pick_no, p.round, p.team) for p in whole.picks
    ]


@pytest.mark.parametrize("missing", ["roundPickNumber", "teamId"])
def test_a_first_round_without_its_columns_falls_back_on_the_pick_order(
    index: SleeperIndex, missing: str
) -> None:
    season = espn_past_season()
    for pick in season["league"]["draftDetail"]["picks"][:3]:
        pick.pop(missing)
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert draft.team_managers == past_season_draft(past(), index, league_id=LEAGUE).team_managers


def test_empty_picks_are_skipped_one_by_one(index: SleeperIndex) -> None:
    season = espn_past_season()
    picks = season["league"]["draftDetail"]["picks"]
    picks[0]["playerId"], picks[1]["playerId"] = -1, 0
    draft = past_season_draft(EspnPastSeason.model_validate(season), index, league_id=LEAGUE)
    assert [p.pick_no for p in draft.picks[:2]] == [3, 4]
    assert len(draft.picks) == len(picks) - 2


def test_only_an_auction_carries_its_budget(index: SleeperIndex) -> None:
    auction = espn_past_season(draft_type="AUCTION")
    draft = past_season_draft(EspnPastSeason.model_validate(auction), index, league_id=LEAGUE)
    assert (draft.draft_type, draft.auction_budget) == (DraftType.AUCTION, 200)
    assert past_season_draft(past(), index, league_id=LEAGUE).auction_budget is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda s: s["league"]["draftDetail"].update(drafted=False), "not finished"),
        (lambda s: s["league"]["draftDetail"].update(picks=[]), "no picks"),
        (
            lambda s: [
                s["league"]["draftDetail"].update(picks=[]),
                s["league"]["settings"]["draftSettings"].update(pickOrder=[1, 2]),
            ],
            "order of teams can't be read",
        ),
        (lambda s: s["league"]["settings"]["draftSettings"].update(type="OFFLINE"), "offline"),
        (
            lambda s: [p.update(playerId=-1) for p in s["league"]["draftDetail"]["picks"]],
            "no picks",
        ),
    ],
)
def test_seasons_that_cant_be_used_are_noted(index: SleeperIndex, change: Any, reason: str) -> None:
    season = espn_past_season()
    change(season)
    drafts, notes = past_drafts(
        [EspnPastSeason.model_validate(season)], index, league_id=LEAGUE, current_season="2027"
    )
    assert drafts == ()
    assert len(notes) == 1
    assert notes[0].startswith("2026: ")
    assert reason in notes[0]


def test_only_earlier_seasons_newest_first_each_once(index: SleeperIndex) -> None:
    seasons = [past("2025"), past("2027"), past("2026"), past("2026")]
    drafts, notes = past_drafts(seasons, index, league_id=LEAGUE, current_season="2027")
    assert [d.season for d in drafts] == ["2026", "2025"]
    assert notes == ("2027: not an earlier season than this draft's",)


def test_at_most_five_seasons_are_read(index: SleeperIndex) -> None:
    seasons = [past(str(2026 - n)) for n in range(MAX_PAST_SEASONS + 2)]
    drafts, _ = past_drafts(seasons, index, league_id=LEAGUE, current_season="2027")
    assert len(drafts) == MAX_PAST_SEASONS


# ------------------------------------------------------------------- owner keys


def test_this_seasons_managers_are_named_by_owner_key() -> None:
    league = EspnLeague.model_validate(espn_league(owner_keys=True))
    context, _ = build_context(league, draft_id="espn-x", league_id=LEAGUE, season="2027")
    assert {m.platform_id: m.user_id for m in context.managers}["5"] == owner_key(5)


@pytest.mark.parametrize(
    "sent",
    ["{0D5F0A11-1111-2222-3333-444455556666}", "AB" * 16, "ab" * 17, 12, None],
)
def test_anything_but_an_owner_key_is_dropped(sent: object) -> None:
    body = espn_league()
    body["teams"][0]["ownerKey"] = sent
    league = EspnLeague.model_validate(body)
    assert league.teams[0].owner_key is None
    assert "ownerKey" not in league.teams[0].model_dump(by_alias=True, exclude_none=True)


# --------------------------------------------------------------- starting styles


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2026/ppr")
    add_adp_season(folder, "2027/ppr")
    return folder


class Feeds:
    def __init__(self, drafts: tuple[CorpusDraft, ...], notes: tuple[str, ...] = ()) -> None:
        self.sent: dict[str, tuple[tuple[CorpusDraft, ...], tuple[str, ...]]] = {
            "espn-feed": (drafts, notes)
        }

    def __call__(self, feed_id: str) -> tuple[tuple[CorpusDraft, ...], tuple[str, ...]] | None:
        return self.sent.get(feed_id)


def context() -> DraftContext:
    league = EspnLeague.model_validate(espn_league(owner_keys=True))
    built, _ = build_context(league, draft_id="espn-feed", league_id=LEAGUE, season="2027")
    return built


def read(models_dir: Path, tmp_path: Path, feeds: Feeds, ctx: DraftContext | None = None) -> Starts:
    settings = HistorySettings(exclusions_file=tmp_path / "ex", salt_file=tmp_path / "salt")
    source = EspnHistory(feeds, ModelStore(models_dir, runs=200).loaded, settings)
    return asyncio.run(source(ctx or context()))


def test_every_manager_starts_from_their_past_draft(
    models_dir: Path, tmp_path: Path, index: SleeperIndex
) -> None:
    drafts, _ = past_drafts([past()], index, league_id=LEAGUE, current_season="2027")
    priors, report = read(models_dir, tmp_path, Feeds(drafts))
    assert (report.drafts_used, report.seasons, report.other_league_drafts) == (1, ("2026",), 0)
    assert (report.managers_matched, report.managers_total) == (10, 10)
    assert set(priors) == {str(team) for team in PICK_ORDER}
    assert report.summary().startswith("league history: 10 of 10 managers matched")
    # A capped pull: history alone never decides.
    assert all(0 < m.weight <= 0.6 for m in report.managers)


def test_a_new_manager_starts_from_the_population(
    models_dir: Path, tmp_path: Path, index: SleeperIndex
) -> None:
    drafts, _ = past_drafts([past()], index, league_id=LEAGUE, current_season="2027")
    body = espn_league(owner_keys=True)
    body["teams"][0]["ownerKey"] = "ff" * 16  # a new owner took over team 1
    league = EspnLeague.model_validate(body)
    ctx, _ = build_context(league, draft_id="espn-feed", league_id=LEAGUE, season="2027")
    priors, report = read(models_dir, tmp_path, Feeds(drafts), ctx)
    assert report.managers_matched == 9
    assert "1" not in priors


def test_excluded_managers_start_from_the_population(
    models_dir: Path, tmp_path: Path, index: SleeperIndex
) -> None:
    exclusions = ExclusionList.load(tmp_path / "ex", salt_file=tmp_path / "salt")
    exclusions.add(owner_key(5))
    exclusions.save(tmp_path / "ex")
    drafts, _ = past_drafts([past()], index, league_id=LEAGUE, current_season="2027")
    priors, report = read(models_dir, tmp_path, Feeds(drafts))
    assert "5" not in priors
    assert report.managers_matched == 9


def test_notes_say_why_there_is_no_history(models_dir: Path, tmp_path: Path) -> None:
    _, report = read(models_dir, tmp_path, Feeds((), ("2026: its draft was not finished",)))
    assert report.notes == ("2026: its draft was not finished",)
    _, report = read(models_dir, tmp_path, Feeds(()))
    assert report.notes == ("the extension found no earlier seasons of this league",)
    gone = Feeds(())
    gone.sent.clear()
    _, report = read(models_dir, tmp_path, gone)
    assert report.notes == ("this ESPN draft is no longer followed",)


def test_an_unreadable_exclusion_list_means_no_history(
    models_dir: Path, tmp_path: Path, index: SleeperIndex
) -> None:
    (tmp_path / "ex").write_text("not a hash\n")
    drafts, _ = past_drafts([past()], index, league_id=LEAGUE, current_season="2027")
    priors, report = read(models_dir, tmp_path, Feeds(drafts))
    assert priors == {}
    assert "could not be read" in report.notes[0]


def test_each_platform_goes_to_its_own_reader() -> None:
    async def espn(ctx: DraftContext) -> Starts:
        return {}, no_history(ctx, "espn reader")

    history = PlatformHistory({Platform.ESPN: espn})
    _, report = asyncio.run(history(context()))
    assert report.notes == ("espn reader",)
    sleeper = context().model_copy(update={"platform": Platform.SLEEPER})
    _, report = asyncio.run(history(sleeper))
    assert report.notes == ("past drafts are not read for sleeper drafts",)


# ------------------------------------------------------------------------- the API


def test_a_feed_started_with_past_seasons_predicts_from_them(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    fake_sleeper.responses["/players/nfl"] = whole_list(sleeper_index_payload())
    body = start_body(owner_keys=True)
    body["history"] = [espn_past_season("2026"), espn_past_season("2027")]
    with espn_api(
        models_dir=models_dir,
        prediction_runs=200,
        profile_exclusions_file=tmp_path / "ex",
        profile_salt_file=tmp_path / "salt",
    ) as api:
        started = api.post(FEEDS, json=body)
        assert started.status_code == 201, started.text
        feed_id = started.json()["feedId"]
        with api.websocket_connect(f"{FEEDS}/{feed_id}/channel") as socket:
            socket.send_json({"slot": 4, "top": 20})
            history: dict[str, Any] = {}
            deadline = time.monotonic() + 30
            while not history.get("draftsUsed") and time.monotonic() < deadline:
                message = socket.receive_json()
                if message["type"] == "availability":
                    history = message["report"]["history"] or {}
        assert history["draftsUsed"] == 1, history
        assert (history["managersMatched"], history["seasons"]) == (10, ["2026"])
        assert "2027: not an earlier season than this draft's" in history["notes"]


def test_past_seasons_are_limited(fake_sleeper: FakeSleeperAPI) -> None:
    body = start_body()
    body["history"] = [copy.deepcopy(espn_past_season(str(2020 + n))) for n in range(6)]
    with espn_api() as api:
        response = api.post(FEEDS, json=body)
    assert response.status_code == 422


def test_the_past_season_board_helper_is_a_full_snake() -> None:
    picks = past_picks(rounds=2)
    assert [p["teamId"] for p in picks[9:11]] == [PICK_ORDER[-1], PICK_ORDER[-1]]
