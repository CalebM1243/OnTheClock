"""Made-up drafts replayed with a new models folder and the live one before a promote: a
folder whose advice is worse or odd is refused, unless the request says so."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontheclock import model_replay, models_cli
from ontheclock.model_replay import Played, ReplayError, Verdict, judge
from ontheclock.model_upload import folder_digest
from ontheclock.prediction.dataset import AdpBook
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import Board
from ontheclock.sanity.synthetic import synthetic_rows
from tests.unit.proofs import prove_it
from tests.unit.test_model_upload import (
    NOW,
    FakeServer,
    done,
    lose_disk,
    request,
    write_models,
)

LEAGUE = League(teams=8, bench=1, season="2025")


def drafts(points: list[float], odd: int = 0) -> list[Played]:
    return [Played(p, "K. Icker in round 6" if n < odd else None) for n, p in enumerate(points)]


LIVE = [2000.0] * 12


@pytest.mark.parametrize(
    ("new", "odd", "live_odd", "stops"),
    [
        ([1950.0, 1990.0] * 6, 0, 0, 1),  # 30 worse, sure
        ([1985.0, 1995.0] * 6, 0, 0, 1),  # 10 worse, sure
        ([1990.0, 1992.0] * 6, 0, 0, 0),  # sure, but too little to stop for
        ([1800.0, 2150.0] * 6, 0, 0, 0),  # 25 worse, could be luck
        ([2050.0, 2010.0] * 6, 0, 0, 0),
        (LIVE, 2, 0, 1),
        (LIVE, 1, 0, 0),
        (LIVE, 4, 3, 0),  # the live models do it too
        ([1950.0, 1990.0] * 6, 3, 1, 2),
    ],
)
def test_what_stops_a_folder(new: list[float], odd: int, live_odd: int, stops: int) -> None:
    assert len(judge(drafts(new, odd), drafts(LIVE, live_odd)).stop) == stops


def test_a_pass_never_says_which_models_are_better() -> None:
    for new in ([1990.0, 1992.0] * 6, [2050.0, 2010.0] * 6, LIVE):
        summary = judge(drafts(new), drafts(LIVE)).summary
        assert "not broken; 12 drafts can't tell which models are better" in summary
        assert "season points" not in summary
        assert "WARNING" not in summary
    refused = judge(drafts([1950.0, 1990.0] * 6), drafts(LIVE))
    assert "-30 season points a draft" in refused.summary


def test_without_the_live_folder_only_early_kickers_count() -> None:
    assert judge(drafts([1.0] * 12), None).stop == ()
    assert "not compared" in judge(drafts([1.0] * 12), None).summary
    assert len(judge(drafts(LIVE, 2), None).stop) == 1


# ------------------------------------------------------------------- before a send


RECIPE = {
    "adp_week_decay": 0.2,
    "adp_kept_drafts": 100,
    "split": "same season, by draft id hash",
    "max_rounds": 22,
    "min_teams": 8,
    "max_teams": 16,
}


def with_recipe(folder: Path, **other: object) -> Path:
    (folder / "report.json").write_text(json.dumps({"info": {**RECIPE, **other}}))
    return folder


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FAKE_SERVER_DIR", str(tmp_path / "server"))
    folder = tmp_path / "data"
    # A retrain of the live folder: the same recipe, so no results file is asked for.
    with_recipe(write_models(folder / "models-live"))
    with_recipe(write_models(folder / "models-new", strength=9.0))
    (folder / "promote").mkdir()
    return folder


class Replays:
    """Stands in for the drafts: what they are to say, and which folders were asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str | None]] = []
        self.verdict: Verdict | ReplayError = Verdict((), "level")

    def __call__(self, folder: Path, live: Path | None, **_: object) -> Verdict:
        self.asked.append((folder.name, None if live is None else live.name))
        if isinstance(self.verdict, ReplayError):
            raise self.verdict
        return self.verdict


@pytest.fixture
def replays(monkeypatch: pytest.MonkeyPatch) -> Replays:
    stand_in = Replays()
    monkeypatch.setattr(model_replay, "compare", stand_in)
    return stand_in


def live_server(data: Path) -> FakeServer:
    return FakeServer(folder_digest(data / "models-live")[1])


def test_a_promote_replays_against_the_live_folder_and_says_what_came_of_it(
    data: Path, replays: Replays
) -> None:
    server = live_server(data)
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert replays.asked == [("models-new", "models-live")]
    said = done(data, "p1")["message"]
    assert said.startswith("models-new is live on the server (level; a retrain: ")


@pytest.mark.parametrize(
    ("verdict", "said"),
    [
        (Verdict(("the advice is worse",), "x"), "the advice is worse"),
        (ReplayError("Sleeper is down"), "no drafts could be replayed with it (Sleeper is down)"),
    ],
)
def test_a_promote_is_refused_unless_the_request_says_so(
    data: Path, replays: Replays, verdict: Verdict | ReplayError, said: str
) -> None:
    server, replays.verdict = live_server(data), verdict
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    assert done(data, "p1")["status"] == "refused"
    assert said in done(data, "p1")["message"]
    request(data, "p2", models="models-new", skip_replay=True, note="the owner asked")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert len(replays.asked) == 1


def test_a_live_folder_that_is_not_here_is_not_guessed(data: Path, replays: Replays) -> None:
    request(data, "p1", models="models-new")
    server = FakeServer("elsewhere")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert "a new recipe needs a results file" in done(data, "p1")["message"]
    assert server.uploads == 0
    assert not replays.asked
    prove_it(data / "models-new", against_digest="elsewhere")
    request(data, "p2", models="models-new")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert replays.asked == [("models-new", None)]


def test_a_draft_that_began_during_the_replay_is_waited_for(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = live_server(data)

    def began(*_: object, **__: object) -> Verdict:
        server.drafts = 1
        return Verdict((), "level")

    monkeypatch.setattr(model_replay, "compare", began)
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 0
    assert (data / "promote" / "p1.json").is_file()


def test_a_folder_changed_during_the_replay_is_not_sent(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = live_server(data)

    def changed(*_: object, **__: object) -> Verdict:
        (data / "models-new" / "report.txt").write_text("another run\n")
        return Verdict((), "level")

    monkeypatch.setattr(model_replay, "compare", changed)
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert server.uploads == 0
    assert "changed while" in done(data, "p1")["message"]


def test_no_other_request_starts_after_a_long_replay(
    data: Path, replays: Replays, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(models_cli, "MORE_REQUESTS_SECONDS", -1.0)
    request(data, "p1", models="models-new")
    assert models_cli.promote(live_server(data), data) == 0  # type: ignore[arg-type]
    assert not replays.asked
    assert (data / "promote" / "p1.json").is_file()


def test_a_resend_and_a_folder_already_live_replay_nothing(data: Path, replays: Replays) -> None:
    server = live_server(data)
    request(data, "p1", models="models-live")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    lose_disk(server)
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert not replays.asked


def test_the_replay_command_sends_nothing(
    data: Path, replays: Replays, capsys: pytest.CaptureFixture[str]
) -> None:
    server, new = live_server(data), data / "models-new"
    assert models_cli.replay(server, new, None) == 0  # type: ignore[arg-type]
    replays.verdict = Verdict(("the advice is worse",), "x")
    assert models_cli.replay(server, new, data / "models-live") == 1  # type: ignore[arg-type]
    assert replays.asked == [("models-new", "models-live")] * 2
    assert "should not go live: the advice is worse" in capsys.readouterr().out
    assert server.uploads == 0


# ---------------------------------------------------------------------- the drafts


@pytest.fixture(scope="module")
def board() -> Board:
    return Board.from_rows(synthetic_rows())


def folder_with_tables(folder: Path, board: Board, players: int | None = None) -> Path:
    write_models(folder)
    table = board.adp_table(LEAGUE)
    book = AdpBook({"2025": table.model_copy(update={"entries": table.entries[:players]})})
    (folder / "adp.json").write_text(json.dumps(book.to_dict(history=False)))
    return folder


@pytest.fixture
def small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model_replay, "ROOMS", (LEAGUE,))
    monkeypatch.setattr(model_replay, "RUNS", 20)
    monkeypatch.setattr(model_replay, "SEASON_DRAWS", 10)
    model_replay._store.cache_clear()


# Twenty seconds of replaying on its own; a busy check machine takes over thirty.
@pytest.mark.timeout(90)
@pytest.mark.usefixtures("small")
def test_a_folder_is_level_with_itself(tmp_path: Path, board: Board) -> None:
    folder = folder_with_tables(tmp_path / "models-a", board)
    said: list[str] = []
    verdict = model_replay.compare(folder, folder, board=board, workers=0, progress=said.append)
    assert verdict.stop == ()
    assert "not broken; 2 drafts can't tell which models are better" in verdict.summary
    assert said[-1] == "2 of 2 drafts replayed"


@pytest.mark.usefixtures("small")
def test_drafts_that_cannot_be_played_say_so(tmp_path: Path, board: Board) -> None:
    folder = folder_with_tables(tmp_path / "models-a", board)
    with pytest.raises(ReplayError, match="only 0 of 2 drafts"):
        model_replay.compare(folder, folder, board=board, workers=0, minutes=0)
    (folder / "archetypes.json").write_text("[]")
    with pytest.raises(ReplayError, match="could not be read"):
        model_replay.compare(folder, folder, board=board, workers=0)


def test_the_newest_season_of_a_folder_is_replayed(tmp_path: Path, board: Board) -> None:
    folder = folder_with_tables(tmp_path / "models-a", board)
    assert model_replay.newest_season(folder) == "2025"
    (folder / "adp.json").write_text("{}")
    with pytest.raises(ReplayError):
        model_replay.newest_season(folder)
