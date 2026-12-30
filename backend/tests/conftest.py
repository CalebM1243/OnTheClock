"""Shared test helpers: fixture loading and a fake Sleeper API on top of respx."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Generator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from ontheclock import privacy
from ontheclock.adapters.sleeper import whole
from ontheclock.adapters.sleeper.client import DEFAULT_BASE_URL, SleeperClient
from ontheclock.api import injury_luck
from ontheclock.luck.health import Files, HealthStore
from ontheclock.luck.injuries import Health
from ontheclock.prediction import forget
from ontheclock.waivers import espn_whole
from ontheclock.waivers.matchup import GameLines, LinesError
from tests import offline
from tests.hand_clock import hand_clock  # noqa: F401  (a fixture)
from tests.heavy_first import HEAVY_FILES, shard_of
from tests.loggers import restored_loggers
from tests.temp_folders import ON_DISK, use_memory

# From import, not a fixture: a server's background read can start after its test ended.
offline.no_outside_connections()

FIXTURES = Path(__file__).parent / "fixtures"
SLEEPER_FIXTURES = FIXTURES / "sleeper"
FIXED_NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def few_players_are_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    """Made-up weeks have a handful of players where real ones have hundreds, and made-up
    ESPN leagues a player or two a team (tests/unit/test_whole_answers.py and
    test_espn_whole.py set the real limits again)."""
    monkeypatch.setattr(whole, "MIN_PROJECTED", 0)
    monkeypatch.setattr(whole, "MIN_INJURED", 0)
    monkeypatch.setattr(espn_whole, "MIN_TEAMS", 99)


use_memory()


@pytest.fixture(autouse=True)
def loggers_as_they_were() -> Iterator[None]:
    """A logger left changed makes a later test in the same worker fail (tests/loggers.py)."""
    with restored_loggers():
        yield


@pytest.fixture
def tmp_path(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Path]:
    """pytest's own, except for the files about the disk (tests/temp_folders.py)."""
    if request.path.name not in ON_DISK:
        yield tmp_path
        return
    with tempfile.TemporaryDirectory() as folder:  # the system's, on the disk
        yield Path(folder)


def load_sleeper(scenario: str, name: str) -> Any:
    return json.loads((SLEEPER_FIXTURES / scenario / f"{name}.json").read_text())


def pytest_ignore_collect(collection_path: Path, config: pytest.Config) -> bool | None:
    """Don't even import the test files of other shards: every worker imports what it
    collects, and importing all of them took longer than a quarter of the tests."""
    shard = os.environ.get("OTC_TEST_SHARD")
    root = Path(__file__).parent
    if not shard or not collection_path.match("test_*.py") or root not in collection_path.parents:
        return None
    number, count = parse_shard(shard)
    return True if shard_of(collection_path.relative_to(root).as_posix(), count) != number else None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep this shard's files (``OTC_TEST_SHARD``, CI), then slow files first
    (tests/heavy_first.py); the order inside a file is kept."""
    root = Path(__file__).parent
    if shard := os.environ.get("OTC_TEST_SHARD"):
        keep_shard(config, items, root, shard)
    rank = {root / name: place for place, name in enumerate(HEAVY_FILES)}
    items.sort(key=lambda item: rank.get(item.path, len(rank)))


def parse_shard(shard: str) -> tuple[int, int]:
    """``shard`` is "1/2": the first of two. Anything else stops the run."""
    number, _, count = shard.partition("/")
    if not (number.isdigit() and count.isdigit() and 1 <= int(number) <= int(count)):
        raise pytest.UsageError(f"OTC_TEST_SHARD must be like 1/2, not {shard!r}")
    return int(number), int(count)


def keep_shard(config: pytest.Config, items: list[pytest.Item], root: Path, shard: str) -> None:
    number, count = parse_shard(shard)
    kept: list[pytest.Item] = []
    left: list[pytest.Item] = []
    for item in items:
        name = item.path.relative_to(root).as_posix()
        (kept if shard_of(name, count) == number else left).append(item)
    config.hook.pytest_deselected(items=left)
    items[:] = kept


@dataclass
class FakeSleeperAPI:
    """Serves Sleeper JSON from a mutable dict of ``path -> payload``.

    Tests change ``responses`` between polls to simulate a live draft, and push onto
    ``failures`` to make the next N requests fail with that status code.
    """

    router: respx.MockRouter
    responses: dict[str, Any] = field(default_factory=dict)
    failures: list[int] = field(default_factory=list)
    broken: dict[str, int] = field(default_factory=dict)
    """``path -> status code`` for paths that fail every time."""
    calls: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.router.get(url__startswith=DEFAULT_BASE_URL).mock(side_effect=self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        self.calls.append(path)
        if self.failures:
            return httpx.Response(self.failures.pop(0))
        if path in self.broken:
            return httpx.Response(self.broken[path])
        if path not in self.responses:
            return httpx.Response(200, content=b"null")  # Sleeper's "not found"
        return httpx.Response(200, json=self.responses[path])

    def load_scenario(self, scenario: str) -> None:
        draft = load_sleeper(scenario, "draft")
        draft_id = draft["draft_id"]
        self.responses[f"/draft/{draft_id}"] = draft
        self.responses[f"/draft/{draft_id}/picks"] = load_sleeper(scenario, "picks")
        self.responses[f"/draft/{draft_id}/traded_picks"] = load_sleeper(scenario, "traded_picks")
        if league_id := draft.get("league_id"):
            league = load_sleeper(scenario, "league")
            self.responses[f"/league/{league_id}"] = league
            self.responses[f"/league/{league_id}/users"] = load_sleeper(scenario, "users")
            self.responses[f"/league/{league_id}/rosters"] = load_sleeper(scenario, "rosters")
            self.responses[f"/league/{league_id}/drafts"] = [draft]

    def add_past_season(
        self,
        scenario: str,
        *,
        league_id: str,
        season: str,
        current_league_id: str | None = None,
        previous_league_id: str | None = None,
        rounds: int = 6,
        status: str = "complete",
        draft_order: dict[str, int] | None = None,
        picks: int | None = None,
    ) -> str:
        """Add an earlier season of ``scenario``'s league: same teams, a finished snake
        draft in which every team took the best player left (ids 5000, 5001, ...).
        Links ``current_league_id`` back to it when given. Returns the past draft's id.
        ``draft_order`` (user id -> slot) seats the managers differently that year."""
        league = load_sleeper(scenario, "league")
        draft = load_sleeper(scenario, "draft")
        draft_id = f"{league_id}9"
        teams = draft["settings"]["teams"]
        draft = draft | {
            "draft_id": draft_id,
            "league_id": league_id,
            "season": season,
            "status": status,
            "start_time": int(datetime(int(season), 8, 20, tzinfo=UTC).timestamp() * 1000),
            "settings": draft["settings"] | {"rounds": rounds, "reversal_round": 0},
            "draft_order": draft_order if draft_order is not None else draft["draft_order"],
        }
        user_of_slot = {slot: user for user, slot in draft["draft_order"].items()}
        made = []
        for n in range(1, (teams * rounds if picks is None else picks) + 1):
            rnd, idx = (n - 1) // teams + 1, (n - 1) % teams
            slot = idx + 1 if rnd % 2 == 1 else teams - idx
            made.append(
                {
                    "draft_id": draft_id,
                    "pick_no": n,
                    "round": rnd,
                    "draft_slot": slot,
                    "roster_id": draft["slot_to_roster_id"][str(slot)],
                    "picked_by": user_of_slot.get(slot),
                    "player_id": str(4999 + n),
                    "is_keeper": None,
                    "metadata": {
                        "first_name": "Player",
                        "last_name": str(4999 + n),
                        "position": "RB",
                    },
                }
            )
        self.responses[f"/league/{league_id}"] = league | {
            "league_id": league_id,
            "season": season,
            "status": "complete",
            "draft_id": draft_id,
            "previous_league_id": previous_league_id,
        }
        self.responses[f"/league/{league_id}/drafts"] = [draft]
        self.responses[f"/league/{league_id}/rosters"] = load_sleeper(scenario, "rosters")
        self.responses[f"/league/{league_id}/users"] = load_sleeper(scenario, "users")
        self.responses[f"/draft/{draft_id}"] = draft
        self.responses[f"/draft/{draft_id}/picks"] = made
        if current_league_id is not None:
            current = self.responses[f"/league/{current_league_id}"]
            self.responses[f"/league/{current_league_id}"] = current | {
                "previous_league_id": league_id
            }
        return draft_id

    def add_other_draft(
        self,
        members: dict[str, int],
        *,
        draft_id: str,
        league_id: str | None = "730000000000000001",
        season: str = "2026",
        teams: int = 12,
        rounds: int = 6,
        draft_type: str = "snake",
        status: str = "complete",
        scoring_type: str = "ppr",
        rec: float = 1.0,
        superflex: bool = True,
        league_type: int = 0,
        best_ball: int = 0,
        claimed: int | None = None,
        day: int = 20,
        listed: bool = True,
    ) -> None:
        """A finished draft in **another** league. ``members`` (user id -> slot) are the
        accounts under test; the other teams belong to strangers (ids starting ``66``),
        ``claimed`` of them in all (default: every team has a manager). Every team took
        the best player left (ids 5000, 5001, ...). The draft is listed under each
        member's ``/user/<id>/drafts/nfl/<season>`` unless ``listed`` is false."""
        order = dict(members)
        taken = set(members.values())
        free = [slot for slot in range(1, teams + 1) if slot not in taken]
        for slot in free[: (teams if claimed is None else claimed) - len(members)]:
            order[f"66{draft_id[-8:]}{slot:02d}"] = slot
        user_of_slot = {slot: user for user, slot in order.items()}
        start = int(datetime(int(season), 8, day, tzinfo=UTC).timestamp() * 1000)
        draft = {
            "draft_id": draft_id,
            "league_id": league_id,
            "type": draft_type,
            "status": status,
            "season": season,
            "sport": "nfl",
            "start_time": start,
            # Sleeper repeats the lineup in the draft's settings.
            "settings": {
                "teams": teams,
                "rounds": rounds,
                "reversal_round": 0,
                "slots_qb": 1,
                "slots_rb": 2,
                "slots_wr": 2,
                "slots_te": 1,
                "slots_flex": 1,
                "slots_super_flex": int(superflex),
                "slots_k": 1,
                "slots_def": 1,
                "slots_bn": 2,
            },
            "metadata": {"scoring_type": scoring_type, "name": "Some Other League"},
            "draft_order": order,
            "slot_to_roster_id": {str(slot): slot for slot in range(1, teams + 1)},
        }
        made = []
        for n in range(1, teams * rounds + 1):
            rnd, idx = (n - 1) // teams + 1, (n - 1) % teams
            slot = idx + 1 if rnd % 2 == 1 else teams - idx
            made.append(
                {
                    "draft_id": draft_id,
                    "pick_no": n,
                    "round": rnd,
                    "draft_slot": slot,
                    "roster_id": slot,
                    "picked_by": user_of_slot.get(slot),
                    "player_id": str(4999 + n),
                    "is_keeper": None,
                    "metadata": {
                        "first_name": "Player",
                        "last_name": str(4999 + n),
                        "position": "RB",
                    },
                }
            )
        self.responses[f"/draft/{draft_id}"] = draft
        self.responses[f"/draft/{draft_id}/picks"] = made
        if league_id is not None:
            lineup = ["QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K", "DEF"]
            self.responses[f"/league/{league_id}"] = {
                "league_id": league_id,
                "name": "Some Other League",
                "season": season,
                "status": "complete",
                "draft_id": draft_id,
                "previous_league_id": None,
                "total_rosters": teams,
                "roster_positions": [*lineup, *(["SUPER_FLEX"] if superflex else []), "BN", "BN"],
                "scoring_settings": {"rec": rec, "pass_td": 4.0},
                "settings": {"type": league_type, "best_ball": best_ball, "num_teams": teams},
            }
        if listed:
            keys = ("draft_id", "league_id", "type", "status", "season", "sport", "start_time")
            for user in members:
                path = f"/user/{user}/drafts/nfl/{season}"
                self.responses[path] = [
                    *self.responses.get(path, []),
                    {key: draft[key] for key in keys},
                ]


@pytest.fixture(autouse=True)
def no_live_injury_news(monkeypatch: pytest.MonkeyPatch) -> None:
    """ESPN leagues would ask the real Sleeper for today's news, and the fixture
    leagues are weeks old by then. Tests of the news switch it back on."""
    monkeypatch.setenv("ONTHECLOCK_ESPN_INJURY_NEWS", "false")
    monkeypatch.setenv("ONTHECLOCK_ESPN_PROJECTION_AVERAGE", "false")


@pytest.fixture(autouse=True)
def no_schedule_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the schedule file unreachable a server would take the week from the real
    Sleeper's scores, and the fixture leagues are weeks old by then. Tests of the
    fallback build their own ``GameLines``."""
    monkeypatch.setenv("ONTHECLOCK_SCHEDULE_FALLBACK", "false")


@pytest.fixture(autouse=True)
def no_warm_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A started server would read Sleeper's state and projections in the background
    (``league_warm_up``), which tests counting Sleeper's calls don't expect. Tests of the
    warm-up switch it on."""
    monkeypatch.setenv("ONTHECLOCK_LEAGUE_WARM_UP", "false")


@pytest.fixture(autouse=True)
def no_shared_sleeper_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests change what the fake Sleeper says between two requests and expect the next
    page to see it; the server keeps answers for up to 20 s. The sharing has its own
    tests (``test_sleeper_shared.py``, ``test_api_waivers.py``), which switch it on."""
    monkeypatch.setenv("ONTHECLOCK_SLEEPER_SHARE_READS", "false")


@pytest.fixture(autouse=True)
def no_live_weekly_stats(monkeypatch: pytest.MonkeyPatch) -> None:
    """ESPN leagues would read the real Sleeper's weekly stats for their kickers and
    defenses. Tests of those values switch them on and give the app their own."""
    monkeypatch.setenv("ONTHECLOCK_ESPN_WAIVER_FORM", "false")


@pytest.fixture(autouse=True)
def no_planner(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A server started by a test would compile the whole-draft planner and send a
    second advice for a pick on the clock. Tests of the planner give their own setting;
    the replay and chaos jobs run with it on, as the real server does."""
    if not any(request.node.get_closest_marker(name) for name in ("replay", "chaos")):
        monkeypatch.setenv("ONTHECLOCK_PLANNER_SECONDS", "0")


@pytest.fixture(autouse=True)
def private_files_stay_in_the_test(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exclusion list and its salt default to files in the home folder. Tests must
    neither read the developer's own nor leave any behind."""
    # Not ``mktemp``, which reads the whole folder to number each new one.
    folder = Path(tempfile.mkdtemp(prefix="ontheclock-home-", dir=tmp_path_factory.getbasetemp()))
    monkeypatch.setattr(privacy, "DEFAULT_EXCLUSIONS_FILE", folder / "profile_exclusions")
    monkeypatch.setattr(privacy, "DEFAULT_SALT_FILE", folder / "profile_salt")
    monkeypatch.delenv(privacy.SALT_ENV, raising=False)
    monkeypatch.setattr(forget, "DEFAULT_FORGOTTEN_FILE", folder / "corpus_forgotten")


CALL_REPORT = pytest.StashKey[pytest.TestReport]()
"""A test's own report (not its setup's or teardown's), for fixtures that say how it went."""


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item,
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report: pytest.TestReport = yield
    if report.when == "call":
        item.stash[CALL_REPORT] = report
    return report


@pytest.fixture
def turn_log(request: pytest.FixtureRequest) -> Iterator[list[Any]]:
    """The turns a replay times (``replay_helpers.Turn``). In CI, where
    ``GITHUB_STEP_SUMMARY`` names a file, they go there as a table once the test is
    over, passed or not (a turn over budget ends the test: the table has the turns
    before it, and the failure)."""
    turns: list[Any] = []
    yield turns
    from tests.replay_helpers import SUMMARY_ENV, write_latency_table

    path = os.environ.get(SUMMARY_ENV)
    if not path:
        return
    report = request.node.stash.get(CALL_REPORT, None)
    outcome = "did not run" if report is None else report.outcome
    if report is not None and report.failed:
        crash = getattr(report.longrepr, "reprcrash", None)
        outcome += f" ({crash.message})" if crash is not None else ""
    write_latency_table(Path(path), request.node.name, turns, outcome)


@pytest.fixture(autouse=True)
def no_injury_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injury luck (#2311) downloads nflverse files: tests get a season with nobody hurt."""
    healthy = Health({}, frozenset(), frozenset(range(1, 19)))
    monkeypatch.setattr(
        injury_luck,
        "HealthStore",
        lambda: HealthStore(lambda _season: Files(healthy, healthy)),
    )


@pytest.fixture(autouse=True)
def no_schedule_download(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app reads the NFL schedule from the internet; tests don't. Without a client of
    its own, :class:`GameLines` fails to read, as when the source is down. A test that
    wants a schedule gives the app its own ``game_lines``."""
    real = GameLines._fetch

    async def fetch(self: GameLines) -> Any:
        if self._client is None:
            raise LinesError("no downloads in tests")
        return await real(self)

    monkeypatch.setattr(GameLines, "_fetch", fetch)


@pytest.fixture
def fake_sleeper() -> Iterator[FakeSleeperAPI]:
    with respx.mock(assert_all_called=False) as router:
        yield FakeSleeperAPI(router)


async def _no_sleep(_: float) -> None:
    return None


@pytest.fixture
async def sleeper_client(fake_sleeper: FakeSleeperAPI) -> Any:
    async with SleeperClient(sleep=_no_sleep, backoff_seconds=0) as client:
        yield client
