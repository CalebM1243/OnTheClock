"""Starting styles for a followed Sleeper draft, read from its managers' past drafts.

The same fake Sleeper as the command line's tests, read through the server's reader.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pytest

from ontheclock.adapters.sleeper import SleeperClient, SleeperDraftSource
from ontheclock.adapters.sleeper.profiles import ProfileLimits
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from ontheclock.prediction.live import LivePredictor, adp_for
from ontheclock.prediction.priors import HistoryReport, ManagerStart
from ontheclock.privacy import ExclusionList
from ontheclock.sessions.history import (
    SERVER_PROFILE_LIMITS,
    HistorySettings,
    SleeperHistory,
    Starts,
    no_history,
)
from ontheclock.sessions.predictions import ModelStore
from tests.conftest import FakeSleeperAPI, load_sleeper
from tests.prediction_helpers import add_adp_season, write_sleeper_models

SNAKE_DRAFT = "1180000000000000101"  # 12 teams, superflex PPR, 30 picks made, one keeper
LAST_YEAR = "1050000000000000001"  # the fixture league's previous_league_id
ANNA, BEN = "800000000000000001", "800000000000000002"  # slots 8 and 12
OTHER_DRAFT = "740000000000000001"


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    folder = write_sleeper_models(tmp_path / "models")
    add_adp_season(folder, "2026/ppr-sf")
    return folder


class Reader:
    """The server's reader for one test: models folder, exclusion list, client."""

    def __init__(self, client: SleeperClient, models_dir: Path, tmp_path: Path) -> None:
        self.client = client
        self.store = ModelStore(models_dir, runs=200)
        self.list_file, self.salt_file = tmp_path / "exclusions", tmp_path / "salt"
        self.limits = SERVER_PROFILE_LIMITS

    def exclude(self, account: str) -> None:
        exclusions = ExclusionList.load(self.list_file, salt_file=self.salt_file)
        exclusions.add(account)
        exclusions.save(self.list_file)

    async def context(self, draft_id: str = SNAKE_DRAFT) -> DraftContext:
        return await SleeperDraftSource(self.client, draft_id).load_context()

    async def read(self, context: DraftContext | None = None, *, seasons: int = 3) -> Starts:
        settings = HistorySettings(
            exclusions_file=self.list_file,
            salt_file=self.salt_file,
            seasons=seasons,
            profiles=self.limits,
        )
        source = SleeperHistory(self.client, self.store.loaded, settings)
        return await source(context or await self.context())


@pytest.fixture
def reader(sleeper_client: SleeperClient, models_dir: Path, tmp_path: Path) -> Reader:
    return Reader(sleeper_client, models_dir, tmp_path)


def user_calls(fake_sleeper: FakeSleeperAPI) -> list[str]:
    return [call for call in fake_sleeper.calls if call.startswith("/user/")]


def start_of(report: HistoryReport, slot: int) -> ManagerStart:
    """The entry of the team in a draft slot (the fixture's roster id per slot)."""
    roster_id = load_sleeper("league_snake_3rr", "draft")["slot_to_roster_id"][str(slot)]
    (entry,) = [m for m in report.managers if m.manager_id == str(roster_id)]
    return entry


async def test_league_history_and_other_leagues_become_starting_styles(
    fake_sleeper: FakeSleeperAPI, reader: Reader, models_dir: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3, BEN: 7}, draft_id=OTHER_DRAFT, league_type=1)
    context = await reader.context()
    priors, report = await reader.read(context)

    assert (report.managers_matched, report.managers_total) == (11, 12)
    assert (report.drafts_used, report.other_league_drafts) == (2, 1)
    assert report.seasons == ("2026",)
    # League history pulls 0.3 x 6/10 and the other league 0.15 x 6/10, as on the
    # command line.
    assert (start_of(report, 8).weight, start_of(report, 12).weight) == (0.27, 0.27)
    assert start_of(report, 4).weight == 0.18
    # Every team with an account is looked up, two seasons each: the server does not
    # know which team a report will be asked for.
    assert len(user_calls(fake_sleeper)) == 22

    # One starting point per matched manager, in the shape the predictor takes.
    assert len(priors) == 11
    assert set(priors) <= set(context.slot_to_manager_id.values())
    for start in priors.values():
        assert start.shape == (2,)  # one style and the autopick style
        assert np.exp(start).sum() == pytest.approx(1.0)
    model, book, max_rounds = reader.store.loaded()
    predictor = LivePredictor(model, adp_for(book, context), runs=200, max_rounds=max_rounds)
    live = predictor.rebuild(DraftEngine(context), priors)
    assert len(live.log_posteriors) == 12

    # Nothing that identifies a person or the other league is in the report.
    printed = report.model_dump_json()
    for secret in ("8000000000000000", OTHER_DRAFT, "730000000000000001", "Some Other League"):
        assert secret not in printed


async def test_someone_who_asked_to_be_left_out_is_never_looked_up(
    fake_sleeper: FakeSleeperAPI, reader: Reader
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3, BEN: 7}, draft_id=OTHER_DRAFT, league_type=1)
    reader.exclude(ANNA)
    priors, report = await reader.read()
    assert not any(ANNA in call for call in user_calls(fake_sleeper))
    anna = start_of(report, 8)
    assert (anna.matched, anna.weight, anna.drafts_used) == (False, 0, 0)
    assert anna.manager_id not in priors
    assert start_of(report, 12).weight == 0.27  # Ben is unaffected
    assert report.managers_matched == 10
    assert "exclu" not in report.model_dump_json()  # the report does not point her out


async def test_no_one_is_read_when_the_exclusion_list_cannot_be_read(
    fake_sleeper: FakeSleeperAPI, reader: Reader, caplog: pytest.LogCaptureFixture
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    context = await reader.context()
    reader.list_file.write_text("this is not a list of hashes\n")
    fake_sleeper.calls.clear()
    with caplog.at_level(logging.WARNING):
        priors, report = await reader.read(context)
    assert priors == {}
    assert report.notes == ("the exclusion list could not be read, so no past drafts are used",)
    assert fake_sleeper.calls == []  # not even the league's own history
    assert "the exclusion list could not be read (ValueError)" in caplog.text


async def test_a_list_that_does_not_exist_yet_is_an_empty_list(
    fake_sleeper: FakeSleeperAPI, reader: Reader
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    assert not reader.list_file.exists()
    _priors, report = await reader.read()
    assert report.drafts_used == 1
    assert not reader.list_file.exists()  # reading never creates it


async def test_a_mock_draft_has_no_past_drafts_and_costs_no_calls(
    fake_sleeper: FakeSleeperAPI, reader: Reader
) -> None:
    fake_sleeper.load_scenario("mock_linear")
    context = await reader.context("1180000000000000202")
    fake_sleeper.calls.clear()
    priors, report = await reader.read(context)
    assert priors == {}
    assert report == no_history(context, "this draft has no league to read past drafts of")
    assert fake_sleeper.calls == []


async def test_league_history_that_cannot_be_read_leaves_the_other_leagues(
    fake_sleeper: FakeSleeperAPI, reader: Reader
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.responses[f"/league/{LAST_YEAR}"] = {"league_id": LAST_YEAR}  # not a league
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    priors, report = await reader.read()
    assert report.notes[0] == "league history could not be read (UnexpectedPayloadError)"
    assert (report.drafts_used, report.other_league_drafts) == (1, 1)
    assert list(priors) == [start_of(report, 8).manager_id]


async def test_boards_deeper_than_the_models_were_fitted_on_are_left_out(
    fake_sleeper: FakeSleeperAPI, reader: Reader, models_dir: Path
) -> None:
    """The limit is the one the models folder records, and an other-league draft over
    it is dropped before its picks are fetched."""
    (models_dir / "report.json").write_text(json.dumps({"info": {"max_rounds": 5}}))
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)  # 6 rounds
    priors, report = await reader.read()
    assert priors == {}
    assert report.drafts_used == 0
    notes = " | ".join(report.notes)
    assert "it had 6 rounds (the model was trained on boards of up to 5)" in notes
    assert "with a deeper board than the model was trained on" in notes
    assert f"/draft/{OTHER_DRAFT}/picks" not in fake_sleeper.calls

    # A folder trained with no limit takes both.
    (models_dir / "report.json").write_text(json.dumps({"info": {"max_rounds": None}}))
    reader.store = ModelStore(models_dir, runs=200)
    _priors, report = await reader.read()
    assert (report.drafts_used, report.other_league_drafts) == (2, 1)


async def test_the_settings_bound_what_is_read(
    fake_sleeper: FakeSleeperAPI, reader: Reader
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    older = "1040000000000000001"
    fake_sleeper.add_past_season(
        "league_snake_3rr", league_id=LAST_YEAR, season="2026", previous_league_id=older
    )
    fake_sleeper.add_past_season("league_snake_3rr", league_id=older, season="2025")
    await reader.read(seasons=1)
    assert f"/league/{older}" not in fake_sleeper.calls
    # The other-leagues reader takes the limits it is given.
    fake_sleeper.calls.clear()
    reader.limits = ProfileLimits(seasons=1)
    await reader.read(seasons=1)
    assert len(user_calls(fake_sleeper)) == 11
    with pytest.raises(ValueError, match="seasons must be in 1"):
        HistorySettings(exclusions_file=reader.list_file, seasons=0)


def test_the_server_asks_for_less_than_the_command_line() -> None:
    server, cli = SERVER_PROFILE_LIMITS, ProfileLimits()
    assert server.max_calls < cli.max_calls
    assert server.drafts_per_manager < cli.drafts_per_manager
    assert HistorySettings(exclusions_file=Path("x")).profiles is server


async def test_the_reads_log_no_account_ids(
    fake_sleeper: FakeSleeperAPI, reader: Reader, caplog: pytest.LogCaptureFixture
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    fake_sleeper.add_past_season("league_snake_3rr", league_id=LAST_YEAR, season="2026")
    fake_sleeper.add_other_draft({ANNA: 3}, draft_id=OTHER_DRAFT, league_type=1)
    context = await reader.context()
    logging.getLogger("httpx").setLevel(logging.INFO)  # the app quiets it; this test reads it
    with caplog.at_level(logging.DEBUG):
        await reader.read(context)
    assert "/user/" in caplog.text  # the request lines are there to check
    assert "8000000000000000" not in caplog.text
    assert OTHER_DRAFT not in caplog.text
