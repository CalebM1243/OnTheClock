"""An ESPN practice draft's computer teams start from their own past drafts, read when the
extension sent the league for Scouting (#2335)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from ontheclock.api import scouting as scouting_api
from ontheclock.league_copies import Copy, Kind, keep_copy
from ontheclock.practice.drafts import ESPN_NO_STYLES, PracticeError, Rehearsals
from ontheclock.prediction.features import N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, load_model, save_model
from ontheclock.privacy import ExclusionList
from ontheclock.scouting.styles import TeamStyles, model_mark
from tests.conftest import FakeSleeperAPI
from tests.espn_helpers import TEAM_IDS, owner_key
from tests.unit.test_api_practice import PRACTICE, espn_snapshot, until
from tests.unit.test_scouting_espn import LEAGUE, PATH, api, models_dir, snapshot

__all__ = ["models_dir"]

SENT = f"/api/v1/espn/leagues/{LEAGUE}/practice"


@pytest.fixture
def two_styles(models_dir: Path) -> Path:
    """The test models with a second style, so that past drafts can tell them apart."""
    path = models_dir / "archetypes.json"
    model = load_model(path)
    assert isinstance(model, LogitMixture)
    other = Weights.from_vector(np.linspace(-1.0, 1.0, N_FEATURES))
    both = LogitMixture(
        components=[model.components[0], other],
        log_prior=np.log([0.4, 0.4, 0.2]),
        autopick=model.autopick,
        name=model.name,
    )
    save_model(both, path)
    return models_dir


def start(client: TestClient) -> list[str]:
    assert client.post(SENT, json=espn_snapshot()).status_code == 200
    answer = client.post(PRACTICE, json={"espnLeague": LEAGUE})
    assert answer.status_code == 201, answer.text
    notes: list[str] = answer.json()["notes"]
    return notes


def stored(client: TestClient) -> TeamStyles | None:
    store = client.app.state.espn_scouting  # type: ignore[attr-defined]
    return store.styles("testclient", LEAGUE)  # type: ignore[no-any-return]


def test_the_computer_teams_start_from_their_past_drafts_and_the_note_says_so(
    fake_sleeper: FakeSleeperAPI, two_styles: Path, tmp_path: Path
) -> None:
    with api(fake_sleeper, tmp_path, models_dir=two_styles) as client:
        without = start(client)
        assert ESPN_NO_STYLES in without
        assert client.post(PATH, json=snapshot("2025", "2026")).status_code == 200
        with_them = start(client)
    assert "The other teams start from their own past drafts (2 seasons)." in with_them
    assert ESPN_NO_STYLES not in with_them


def test_the_styles_are_shares_per_team_and_differ_from_the_average(
    fake_sleeper: FakeSleeperAPI, two_styles: Path, tmp_path: Path
) -> None:
    body = snapshot("2026")
    body["teams"][1]["ownerKey"] = owner_key(99)  # took the team over: no past
    exclusions = ExclusionList.load(tmp_path / "exclusions", salt_file=tmp_path / "salt")
    exclusions.add(owner_key(5))
    exclusions.save(tmp_path / "exclusions")
    with api(fake_sleeper, tmp_path, models_dir=two_styles) as client:
        assert client.post(PATH, json=body).status_code == 200
        styles = stored(client)
    assert styles is not None
    assert str(TEAM_IDS[1]) not in styles.priors
    assert "5" not in styles.priors
    assert any(not np.allclose(v, np.log([0.4, 0.4, 0.2])) for v in styles.priors.values())


def test_the_saved_copy_holds_numbers_only_and_comes_back(
    fake_sleeper: FakeSleeperAPI, two_styles: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved: list[bytes] = []
    real = keep_copy

    async def keep(*args: Any) -> None:
        saved.append(args[3])
        await real(*args)

    monkeypatch.setattr(scouting_api, "keep_copy", keep)
    with api(fake_sleeper, tmp_path, models_dir=two_styles) as client:
        assert client.post(PATH, json=snapshot("2026")).status_code == 200
        styles = stored(client)
    assert styles is not None
    new = json.loads(saved[0])["styles"]
    assert set(new) == {"version", "model", "seasons", "priors", "sameLeague"}
    assert set(new["priors"]) <= {str(t) for t in TEAM_IDS}
    assert "owner" not in json.dumps(new).lower()
    assert "Player" not in json.dumps(new)
    assert TeamStyles.read(new) == styles
    # After a restart: the styles come back with the report, and only to their account.
    with api(fake_sleeper, tmp_path, models_dir=two_styles) as restarted:
        copy = Copy(Kind.SCOUTING, LEAGUE, datetime.now(UTC), saved[0])
        asyncio.run(scouting_api.restore_scouting(restarted.app, "account:1", copy, 0.0))()  # type: ignore[arg-type]
        store = restarted.app.state.espn_scouting  # type: ignore[attr-defined]
        assert store.styles("account:1", LEAGUE) == styles
        assert store.styles("account:2", LEAGUE) is None
        older = json.loads(saved[0])
        del older["styles"]
        copy = Copy(Kind.SCOUTING, LEAGUE, datetime.now(UTC), json.dumps(older).encode())
        asyncio.run(scouting_api.restore_scouting(restarted.app, "account:3", copy, 0.0))()  # type: ignore[arg-type]
        assert store.get("account:3", LEAGUE) is not None
        assert store.styles("account:3", LEAGUE) is None


def test_a_copy_without_styles_or_from_another_version_reads_as_none() -> None:
    assert TeamStyles.read(None) is None
    assert TeamStyles.read({"version": 2}) is None
    assert TeamStyles.read({"version": 1, "model": "x"}) is None


def test_a_new_pick_model_drops_the_styles(two_styles: Path) -> None:
    model = load_model(two_styles / "archetypes.json")
    styles = TeamStyles(model_mark(model), 1, {"3": (-0.5, -1.2, -2.3)}, ("3",))
    assert styles.starts(model) is not None
    assert isinstance(model, LogitMixture)
    newer = LogitMixture(
        components=list(reversed(model.components)),
        log_prior=model.log_prior,
        autopick=model.autopick,
        name=model.name,
    )
    assert styles.starts(newer) is None


def test_your_first_rounds_are_played_against_the_same_styles(
    fake_sleeper: FakeSleeperAPI, two_styles: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The seats of "Your first rounds" are those of a practice draft (#3044), and the
    league read again with other styles is played again the same day."""
    seats: list[Rehearsals] = []
    with api(fake_sleeper, tmp_path, models_dir=two_styles) as client:
        drafts = client.app.state.practice_drafts  # type: ignore[attr-defined]
        real = drafts.rehearsals

        async def watched(*args: Any, **kwargs: Any) -> Rehearsals:
            seats.append(await real(*args, **kwargs))
            raise PracticeError("seen")

        monkeypatch.setattr(drafts, "rehearsals", watched)

        def ask() -> None:
            before = len(seats)
            body = {"espnLeague": LEAGUE, "slot": 1}
            assert client.post(f"{PRACTICE}/first-rounds", json=body).status_code == 200
            until(lambda: len(seats), lambda n: n > before)

        assert client.post(SENT, json=espn_snapshot()).status_code == 200
        ask()
        assert client.post(PATH, json=snapshot("2025", "2026")).status_code == 200
        ask()
    average, own = (one.new(np.random.default_rng(1)) for one in seats)
    assert ESPN_NO_STYLES in average.notes
    assert "The other teams start from their own past drafts (2 seasons)." in own.notes


def test_the_mark_changes_with_any_style() -> None:
    one = TeamStyles("m", 1, {"3": (-0.5, -1.2)}, ("3",))
    assert one.mark == TeamStyles("m", 1, {"3": (-0.5, -1.2)}, ("3",)).mark
    assert one.mark != TeamStyles("m", 1, {"3": (-0.5, -1.3)}, ("3",)).mark
