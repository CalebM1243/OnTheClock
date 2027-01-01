"""What a new models folder needs beyond the 12 drafts: nothing for a retrain, a results
file of a large run for a repair or a new recipe."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from ontheclock import model_proof, model_replay, models_cli
from ontheclock.cli import main
from ontheclock.model_proof import ProofError, change_kind, read_proof, require_proof
from ontheclock.model_replay import Played, ReplayError
from ontheclock.model_upload import PROOF_FILE, folder_digest
from ontheclock.sanity.simulate import Board
from tests.unit.proofs import prove_it
from tests.unit.test_model_replay import (
    LEAGUE,
    Replays,
    folder_with_tables,
    with_recipe,
)
from tests.unit.test_model_upload import NOW, FakeServer, done, lose_disk, request, write_models


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("FAKE_SERVER_DIR", str(tmp_path / "server"))
    folder = tmp_path / "data"
    with_recipe(write_models(folder / "models-live"))
    (folder / "promote").mkdir()
    return folder


@pytest.fixture
def replays(monkeypatch: pytest.MonkeyPatch) -> Replays:
    stand_in = Replays()
    monkeypatch.setattr(model_replay, "compare", stand_in)
    return stand_in


def retrain(data: Path) -> Path:
    return with_recipe(write_models(data / "models-new", strength=9.0), seconds=5)


def repair(data: Path) -> Path:
    """The live folder with other average-pick tables, and nothing else changed."""
    folder = with_recipe(write_models(data / "models-new"))
    tables = json.loads((folder / "adp.json").read_text())
    (folder / "adp.json").write_text(json.dumps(tables, indent=2))
    return folder


def new_recipe(data: Path) -> Path:
    return with_recipe(write_models(data / "models-new", strength=9.0), adp_week_decay=1.0)


def live_of(data: Path) -> str:
    return folder_digest(data / "models-live")[1]


def ask(folder: Path, data: Path, repairs: str = "") -> str:
    return require_proof(
        folder, data / "models-live", folder_digest(folder)[1], live_of(data), repairs
    )


def test_each_kind_of_change_is_known(data: Path) -> None:
    live = data / "models-live"
    assert change_kind(retrain(data), live, "") == "retrain"
    assert change_kind(data / "models-new", None, "") == "new recipe"
    assert change_kind(new_recipe(data), live, "") == "new recipe"
    folder = repair(data)
    assert change_kind(folder, live, "thin tables") == "repair"
    # Tables changed alone with no fault named are not a training run.
    assert change_kind(folder, live, "  ") == "new recipe"
    # A fault named does not make more than tables a repair.
    assert change_kind(new_recipe(data), live, "thin tables") == "new recipe"


@pytest.mark.parametrize("part", model_proof.PARTS)
def test_a_part_switched_on_is_a_new_recipe(data: Path, part: str) -> None:
    folder = retrain(data)
    model = json.loads((folder / "archetypes.json").read_text())
    model[part] = {"set": 1}
    (folder / "archetypes.json").write_text(json.dumps(model))
    assert change_kind(folder, data / "models-live", "") == "new recipe"


def test_a_folder_that_does_not_name_its_whole_recipe_is_another_one(data: Path) -> None:
    folder = retrain(data)
    for old in (data / "models-live", folder):
        info = json.loads((old / "report.json").read_text())["info"]
        kept = info.pop("adp_kept_drafts")
        (old / "report.json").write_text(json.dumps({"info": info}))
        assert change_kind(folder, data / "models-live", "") == "new recipe"
        with_recipe(old, adp_kept_drafts=kept)
    (folder / "report.json").write_text("[]")
    assert change_kind(folder, data / "models-live", "") == "new recipe"


def test_a_repair_passes_unless_its_whole_range_is_below_zero(data: Path) -> None:
    folder = repair(data)
    prove_it(folder, drafts=1000, mean=-1.0, low=-3.0, high=1.0)
    assert "a repair: 1,000 made-up drafts -1.0" in ask(folder, data, "thin tables")
    prove_it(folder, drafts=1000, mean=-2.5, low=-4.0, high=-1.0)
    with pytest.raises(ProofError, match="loses points for sure"):
        ask(folder, data, "thin tables")


def test_a_new_recipe_needs_its_whole_range_above_minus_two(data: Path) -> None:
    folder = new_recipe(data)
    prove_it(folder, mean=-1.0, low=-3.0, high=1.0)
    with pytest.raises(ProofError, match="whole range above -2"):
        ask(folder, data)
    prove_it(folder, mean=-0.5, low=-1.9, high=0.9, kind="real")
    assert "a new recipe: 1,600 real drafts" in ask(folder, data)


@pytest.mark.parametrize(
    ("changed", "said"),
    [
        ({"drafts": 1599}, "this one has 1,599"),
        ({"new_digest": "other"}, "different new folder"),
        ({"against_digest": "other"}, "other models than the live ones"),
        ({"mean": float("nan")}, "not finite"),
        ({"high": float("inf")}, "not finite"),
        ({"low": 10**400}, "not finite"),
        ({"low": 2.0, "high": 1.0}, "low above its high"),
        ({"drafts": "1600"}, "malformed"),
        ({"drafts": True}, "malformed"),
        ({"mean": None}, "malformed"),
        ({"kind": "guessed"}, "malformed"),
        ({"format": 2}, "malformed"),
        ({"extra": 1}, "malformed"),
    ],
)
def test_what_is_wrong_with_a_results_file_is_said(
    data: Path, changed: dict[str, object], said: str
) -> None:
    folder = new_recipe(data)
    prove_it(folder, **changed)
    with pytest.raises(ProofError, match=said):
        ask(folder, data)


@pytest.mark.parametrize(
    ("text", "said"),
    [(None, "has no"), ("{", "not JSON"), ("[]", "malformed"), (" " * 20_000, "too large")],
)
def test_a_missing_or_unreadable_results_file_is_refused(
    data: Path, text: str | None, said: str
) -> None:
    folder = new_recipe(data)
    if text is not None:
        (folder / PROOF_FILE).write_text(text)
    with pytest.raises(ProofError, match=said):
        ask(folder, data)


def test_the_results_file_is_no_part_of_the_folder_and_is_never_sent(data: Path) -> None:
    folder = new_recipe(data)
    before = folder_digest(folder)
    prove_it(folder)
    assert folder_digest(folder) == before
    assert PROOF_FILE.encode() not in models_cli.zip_folder(folder)


# ------------------------------------------------------------------- the promote


def test_a_promote_asks_before_it_plays_a_draft(data: Path, replays: Replays) -> None:
    folder, server = new_recipe(data), FakeServer(live_of(data))
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert "it has no replay-proof.json" in done(data, "p1")["message"]
    assert server.uploads == 0
    assert not replays.asked
    prove_it(folder)
    request(data, "p2", models="models-new")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert "a new recipe: 1,600" in done(data, "p2")["message"]


def test_a_repair_is_named_in_the_request(data: Path, replays: Replays) -> None:
    folder, server = repair(data), FakeServer(live_of(data))
    prove_it(folder, drafts=1000, low=-3.0, high=1.0)
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    request(data, "p2", models="models-new", repairs="thin December tables")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


@pytest.mark.parametrize("fields", [{"skip_replay": True}, {"skip_replay": True, "note": " "}])
def test_skipping_takes_a_reason(data: Path, fields: dict[str, object]) -> None:
    new_recipe(data)
    server = FakeServer(live_of(data))
    request(data, "p1", models="models-new", **fields)
    assert models_cli.promote(server, data) == 1  # type: ignore[arg-type]
    assert 'needs a "note"' in done(data, "p1")["message"]
    request(data, "p2", models="models-new", skip_replay=True, note="the owner asked")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    assert server.uploads == 1


def test_a_server_with_no_models_asks_for_no_results_file(data: Path, replays: Replays) -> None:
    server = FakeServer(live_of(data))
    lose_disk(server)
    new_recipe(data)
    request(data, "p1", models="models-new")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]


def test_the_resend_needs_no_file(data: Path, replays: Replays) -> None:
    server = FakeServer(live_of(data))
    request(data, "p1", models="models-live")
    assert models_cli.promote(server, data) == 0  # type: ignore[arg-type]
    lose_disk(server)
    assert models_cli.resend(server, data, NOW) == 0  # type: ignore[arg-type]
    assert server.uploads == 1
    assert not replays.asked


# ------------------------------------------------------------------- a large run


@pytest.fixture(scope="module")
def board() -> Board:
    from ontheclock.sanity.synthetic import synthetic_rows

    return Board.from_rows(synthetic_rows())


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch, board: Board) -> list[int]:
    """Stands in for each draft (points that depend on its seed) and for Sleeper."""
    played: list[int] = []

    def play(_: Board, __: object, seed: int, store: str) -> Played:
        played.append(seed)
        new = store.endswith("models-new")
        return Played(2000.0 + (seed % 7) * (3 if new else 1), "K" if seed % 5 == 0 else None)

    monkeypatch.setattr(model_replay, "play", play)
    monkeypatch.setattr(model_replay, "_store", str)
    monkeypatch.setattr(model_replay, "ROOMS", (LEAGUE,))
    monkeypatch.setattr(model_replay, "read_board", lambda _: board)
    return played


def test_a_run_stopped_halfway_gives_the_numbers_of_one_run(
    tmp_path: Path, board: Board, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    old = folder_with_tables(tmp_path / "models-live", board)
    new = folder_with_tables(tmp_path / "models-new", board)
    (new / "report.txt").write_text("another\n")
    whole = model_replay.prove(new, old, drafts=60, workers=0)
    assert read_proof(new) == whole
    assert (whole.drafts, whole.kind) == (60, "made-up")
    assert whole.low < whole.mean < whole.high
    assert whole.early_new == whole.early_against == 12
    assert not set(range(model_replay.SEED, model_replay.SEED + 12)) & set(quick)

    real = model_replay.play

    def stops(*args: object) -> Played:
        if len(quick) >= 50:
            raise KeyboardInterrupt
        return real(*args)  # type: ignore[arg-type]

    quick.clear()
    (new / PROOF_FILE).unlink()
    monkeypatch.setattr(model_replay, "play", stops)
    with pytest.raises(KeyboardInterrupt):
        model_replay.prove(new, old, drafts=60, workers=0)
    with (new / model_replay.PART_FILE).open("a") as sink:
        sink.write('{"draft": 25, "pla')  # a line the stop cut short
    assert (new / model_replay.BOARD_FILE).is_file()
    monkeypatch.setattr(model_replay, "play", real)
    monkeypatch.setattr(model_replay, "read_board", lambda _: pytest.fail("read again"))
    quick.clear()
    said: list[str] = []
    again = model_replay.prove(new, old, drafts=60, workers=0, progress=said.append)
    assert replace(again, played_at=whole.played_at) == whole
    assert len(quick) == 2 * (60 - 25)
    assert said[-1] == "60 of 60 drafts played"
    assert not (new / model_replay.PART_FILE).exists()
    assert not (new / model_replay.BOARD_FILE).exists()


def test_drafts_of_other_folders_are_not_carried_on(
    tmp_path: Path, board: Board, quick: list[int]
) -> None:
    old = folder_with_tables(tmp_path / "models-live", board)
    new = folder_with_tables(tmp_path / "models-new", board)
    (new / model_replay.PART_FILE).write_text(
        json.dumps({"new": "other"}) + '\n{"draft": 0, "played": [[1, null], [1, null]]}\n'
    )
    model_replay.prove(new, old, drafts=3, workers=0)
    assert len(quick) == 6


def test_no_file_is_written_for_drafts_that_failed_or_a_folder_that_changed(
    tmp_path: Path, board: Board, quick: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    old = folder_with_tables(tmp_path / "models-live", board)
    new = folder_with_tables(tmp_path / "models-new", board)
    with pytest.raises(ReplayError, match="at least 2"):
        model_replay.prove(new, old, drafts=1)

    def breaks(*_: object) -> Played:
        raise ValueError("boom")

    real = model_replay.play
    monkeypatch.setattr(model_replay, "play", breaks)
    with pytest.raises(ReplayError, match="boom"):
        model_replay.prove(new, old, drafts=4, workers=0)

    def changes(*args: object) -> Played:
        (old / "report.txt").write_text("changed\n")
        return real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(model_replay, "play", changes)
    with pytest.raises(ReplayError, match="models-live changed"):
        model_replay.prove(new, old, drafts=4, workers=0)
    assert not (new / PROOF_FILE).exists()


def test_the_command_writes_the_file_and_sends_nothing(
    data: Path, board: Board, quick: list[int], capsys: pytest.CaptureFixture[str]
) -> None:
    folder_with_tables(data / "models-live", board)
    new = folder_with_tables(data / "models-new", board)
    server = FakeServer(live_of(data))
    assert models_cli.replay(server, new, None, proof=True, drafts=4) == 0  # type: ignore[arg-type]
    assert read_proof(new).drafts == 4
    assert "Written into models-new" in capsys.readouterr().out
    assert models_cli.replay(server, new, None, proof=True, drafts=1) == 1  # type: ignore[arg-type]
    elsewhere = FakeServer("elsewhere")
    assert models_cli.replay(elsewhere, new, None, proof=True) == 1  # type: ignore[arg-type]
    assert "name one with --against" in capsys.readouterr().err
    assert server.uploads == 0


def test_the_projections_kept_for_a_run_read_back_the_same(
    tmp_path: Path, board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_replay, "read_board", lambda _: board)
    model_replay._proof_board(tmp_path, board.season, False)
    again = model_replay._proof_board(tmp_path, board.season, True)
    assert again.rows == board.rows
    assert again.baselines(LEAGUE) == board.baselines(LEAGUE)


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (["push", "models-new", "--skip-replay"], "needs --note"),
        (["push", "models-new", "--skip-replay", "--note", " "], "needs --note"),
        (["replay", "models-new", "--drafts", "10"], "goes with --proof"),
    ],
)
def test_the_command_line_asks_for_what_goes_together(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], said: str
) -> None:
    monkeypatch.setenv("ONTHECLOCK_MODELS_TOKEN", "token")
    with pytest.raises(SystemExit, match=said):
        main(["admin", "models", *argv, "--server", "http://localhost"])
