"""The draft-night backup (``deploy/draft-backup.ps1``, docs/DRAFT_DAY.md) serves a draft.

The real server, started with exactly the settings and command line the script prints
(``-Action Settings``; only the Sleeper address and a zero retry wait are added, so a
fake Sleeper can stand in and a test need not wait out back-offs), is given the recorded
ESPN mock joined at pick 41 the way the extension does (a feed started with the league,
the room's lines sent, the panel's channel followed), and must give advice for the pick
on the clock within 20 s of the program starting. Then again with Sleeper down and only
the copy of its projections the first run kept.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from websockets.sync.client import connect

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.sanity.espn_scoring import standard_mock_items
from tests.chaos.fake_sleeper import FakeSleeper, wait_until
from tests.chaos.harness import SCALE, free_port
from tests.chaos.test_espn_draft_night_chaos import LEAGUE_ID, MINE, RECORDING, TEAMS, real_picks
from tests.espn_helpers import LINEUP, espn_league, whole_list
from tests.espn_replay import espn_ids, load, snake_team
from tests.replay_helpers import write_models

SCRIPT = Path(__file__).resolve().parents[3] / "deploy" / "draft-backup.ps1"
JOINED_AT = 40
"""Picks made when the PC joins (so the 41st is on the clock)."""
ADVICE_SECONDS = 20 * SCALE
"""From starting the program to advice for the pick on the clock."""
SEASONS = range(2024, 2033)
"""The fake Sleeper has the projections for each, so the run does not depend on today."""


def _settings(repo: Path, models: Path, port: int, sleeper: str) -> dict[str, Any]:
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("PowerShell is needed to read the script's settings")
    shown = subprocess.run(  # noqa: S603 (our own script)
        [
            pwsh,
            *("-NoProfile", "-File", str(SCRIPT), "-Action", "Settings"),
            *("-RepoRoot", str(repo), "-Models", str(models)),
            *("-Port", str(port), "-SleeperUrl", sleeper),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    return json.loads(shown)  # type: ignore[no-any-return]


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository as the script finds it: a backend Python and a models folder."""
    folder = tmp_path / "repo"
    python = folder / "backend" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("")  # only has to exist: the test runs the server with its own Python
    return folder


def _advice_for_pick_41(port: int, started: float) -> dict[str, Any]:
    base = f"http://127.0.0.1:{port}"
    wait_until(lambda: _healthy(base), ADVICE_SECONDS, "the server answering /healthz", every=0.2)
    picks = real_picks()
    teams = list(range(1, TEAMS + 1))
    league = espn_league(
        teams=teams,
        pick_order=teams,
        lineup=LINEUP,
        scoring=[item.model_dump(by_alias=True) for item in standard_mock_items()],
    )
    body = {
        "leagueId": str(LEAGUE_ID),
        "season": "2026",
        "teamId": MINE,
        "league": league,
        "players": load("espn_players.json"),
    }
    started_feed = httpx.post(f"{base}/api/v1/espn/feeds", json=body, timeout=30)
    assert started_feed.status_code == 201, started_feed.text
    feed = started_feed.json()
    on_clock = snake_team(JOINED_AT + 1, TEAMS)
    init = encode_init(
        picks[:JOINED_AT],
        league_id=LEAGUE_ID,
        board_size=TEAMS * RECORDING["rounds"],
        my_team=MINE,
    )
    lines = [f"INIT {init} {'#' * 2048}", f"SELECTING {on_clock} 30000"]
    sent = httpx.post(
        f"{base}/api/v1/espn/feeds/{feed['feedId']}/frames",
        json={"writeKey": feed["writeKey"], "lines": lines},
        timeout=30,
    )
    assert sent.is_success, sent.text
    url = f"ws://127.0.0.1:{port}/api/v1/espn/feeds/{feed['feedId']}/channel"
    with connect(url, max_size=None) as channel:
        channel.send(json.dumps({"token": None, "slot": MINE, "advice": True}))
        while time.monotonic() - started < ADVICE_SECONDS:
            message = json.loads(channel.recv(timeout=ADVICE_SECONDS))
            if message.get("type") == "adviceUnavailable":
                raise AssertionError(f"no advice: {message.get('detail')}")
            if message.get("type") == "advice":
                return message  # type: ignore[no-any-return]
    raise AssertionError(f"no advice within {ADVICE_SECONDS:.0f} s of starting")


def _healthy(base: str) -> bool:
    try:
        return bool(httpx.get(f"{base}/healthz", timeout=1).is_success)
    except httpx.HTTPError:
        return False


class _Backup:
    """The script's server, started the way the script starts it."""

    def __init__(self, shown: dict[str, Any], port: int, log: Path) -> None:
        self.port = port
        env = {k: v for k, v in os.environ.items() if not k.startswith("ONTHECLOCK_")}
        env.update({k: str(v) for k, v in shown["env"].items()})
        env["ONTHECLOCK_SLEEPER_RETRY_BACKOFF_SECONDS"] = "0"
        workdir = Path(shown["workDir"])
        workdir.mkdir(parents=True, exist_ok=True)
        with log.open("ab") as out:
            self.process = subprocess.Popen(  # noqa: S603 (our own launcher)
                [sys.executable, *shown["arguments"]],
                cwd=workdir,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
            )
        self.started = time.monotonic()
        self.log = log

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(30)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(10)


@pytest.fixture
def sleeper() -> Iterator[FakeSleeper]:
    rows = load("projections_2026.json")
    with FakeSleeper() as fake:
        fake.set("/players/nfl", whole_list(load("sleeper_players.json")))
        for season in SEASONS:
            fake.projections[str(season)] = rows
        yield fake


@pytest.mark.chaos
@pytest.mark.timeout(240)
def test_the_backup_serves_a_draft_joined_late_even_with_sleeper_down(
    tmp_path: Path, repo: Path, sleeper: FakeSleeper
) -> None:
    rows = load("projections_2026.json")
    models = write_models(repo / "data" / "models-test", rows, adp_key="adp_ppr", season="2026")
    port = free_port()
    shown = _settings(repo, models, port, f"http://127.0.0.1:{sleeper.port}")
    env = shown["env"]
    assert set(k for k in env if "SLEEPER" not in k) == {
        "ONTHECLOCK_ADVICE_PROJECTIONS",
        "ONTHECLOCK_DEPLOYED_COMMIT",
        "ONTHECLOCK_MODELS_DIR",
        "ONTHECLOCK_KEPT_DIR",
    }
    kept = Path(env["ONTHECLOCK_KEPT_DIR"])
    taken = espn_ids()

    def run(what: str) -> None:
        server = _Backup(shown, port, tmp_path / f"{what}.log")
        try:
            advice = _advice_for_pick_41(port, server.started)
            options = advice["advice"]["advice"]["options"]
            assert options, (what, advice)
            gone = {player for _team, player in real_picks()[:JOINED_AT]}
            assert taken.get(options[0]["playerId"]) not in gone, (what, advice)
            assert advice.get("noOddsBecause") is None, (what, advice.get("noOddsBecause"))
            print(f"{what}: advice {time.monotonic() - server.started:.1f} s after starting")
        except Exception:
            print(server.log.read_text(errors="replace")[-3000:])
            raise
        finally:
            server.stop()

    run("sleeper up")
    wait_until(
        lambda: list(kept.glob("projections-*.json.gz")), 10, "a kept copy of the projections"
    )

    # Sleeper is down; the only projections are the copy the first run kept.
    sleeper.misbehave("fail")
    port = free_port()
    shown = _settings(repo, models, port, f"http://127.0.0.1:{sleeper.port}")
    run("sleeper down, saved copy")


def _run_script(
    repo: Path, *arguments: str, timeout: float = 150
) -> subprocess.CompletedProcess[str]:
    pwsh = shutil.which("pwsh")
    if pwsh is None:
        pytest.skip("PowerShell is needed to run the script")
    return subprocess.run(  # noqa: S603 (our own script)
        [pwsh, "-NoProfile", "-File", str(SCRIPT), "-RepoRoot", str(repo), *arguments],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


@pytest.mark.chaos
@pytest.mark.timeout(240)
def test_check_passes_over_models_the_real_server_cannot_read(
    tmp_path: Path, repo: Path, sleeper: FakeSleeper
) -> None:
    """Outside production a server says its models are present when the files merely exist;
    the script makes it load them, so a newest folder that can't be read is passed over
    for the older good one, and the real server (the repository's own virtual
    environment, a fake Sleeper) is what says so."""
    backend = Path(__file__).resolve().parents[2]
    python = repo / "backend" / ".venv"
    venv = backend / ".venv"
    if not venv.is_dir():
        pytest.skip("the backend's virtual environment is needed")
    shutil.rmtree(python)  # the fixture's stand-in; this test uses the real one
    python.symlink_to(venv, target_is_directory=True)
    rows = load("projections_2026.json")
    good = write_models(repo / "data" / "models-good", rows, adp_key="adp_ppr", season="2026")
    bad = repo / "data" / "models-bad"
    bad.mkdir()
    (bad / "archetypes.json").write_text("{}")
    (bad / "adp.json").write_text('{"cut": ')
    os.utime(good, (1_700_000_000, 1_700_000_000))  # older than the broken folder
    done = _run_script(repo, "-Action", "Check", "-SleeperUrl", f"http://127.0.0.1:{sleeper.port}")
    out = done.stdout + done.stderr
    assert done.returncode == 0, out
    assert "did not accept" in out, out
    assert str(bad) in out, out
    assert f"Models: {good}" in out, out
    kept = list((repo / "data" / "draft-backup" / "kept").glob("projections-*.json.gz"))
    assert kept, out
