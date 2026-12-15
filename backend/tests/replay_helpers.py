"""What the real-draft replays share (``test_replay_real_*``): the time budgets, a small
pick model over the projections' ADP, the projections served by season, a channel
reader with a deadline, and the sanity checker's verdict on the team the advice drafted.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from starlette.testclient import WebSocketTestSession

from ontheclock.domain.enums import Position
from ontheclock.domain.models import PlayerRef
from ontheclock.prediction.adp import AdpEntry, AdpTable
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.features import FEATURE_NAMES, N_FEATURES, Weights
from ontheclock.prediction.models import LogitMixture, save_model
from ontheclock.sanity.checks import Verdict, judge
from ontheclock.sanity.leagues import League
from ontheclock.sanity.simulate import SeatResult
from tests.conftest import FakeSleeperAPI

PROJECTIONS_URL = "https://api.sleeper.com/projections/nfl/"

FIRST_ADVICE_SECONDS = float(os.environ.get("OTC_REPLAY_FIRST_ADVICE_SECONDS", "6"))
"""From the pick before the turn reaching the server to advice for the turn on the
channel. Loose here, for a machine busy with other tests; the CI job that runs the
replays alone on one CPU (as the server runs on Railway) sets a tight one."""
FRESH_ADVICE_SECONDS = float(os.environ.get("OTC_REPLAY_FRESH_ADVICE_SECONDS", "12"))
"""The same, to advice on that board's own pick odds. (On one CPU this once took ~6 s:
the channel waited for its five-second tick to use odds that came in while the first
advice was worked out.)"""

NO_ADP = 999.0


def by_adp(rows: Sequence[Mapping[str, Any]], adp_key: str) -> list[Mapping[str, Any]]:
    """Projection rows by the ADP list ``adp_key`` (no ADP: last)."""
    return sorted(rows, key=lambda r: r["stats"].get(adp_key, NO_ADP))


def write_models(
    folder: Path, rows: Sequence[Mapping[str, Any]], *, adp_key: str, season: str
) -> Path:
    """A models folder as ``predict train`` writes it, small: one style that takes the
    best player left by ADP, an autopick style that does so more surely, and a table
    of the projections' ADP (``adp_key``) for the draft's season. (The trained models
    stay off the repository.)"""
    entries = []
    for row in by_adp(rows, adp_key):
        adp = row["stats"].get(adp_key)
        position = row["player"]["position"]
        if adp is None or adp >= NO_ADP or position not in Position.__members__:
            continue
        entries.append(
            AdpEntry(
                player_id=row["player_id"],
                name=f"{row['player']['first_name']} {row['player']['last_name']}",
                position=Position(position),
                adp=float(adp),
                sd=max(2.0, adp * 0.15),
                drafted_share=1.0,
            )
        )
    table = AdpTable(key=season, drafts=40, entries=tuple(entries))
    folder.mkdir(parents=True)
    (folder / "adp.json").write_text(json.dumps(AdpBook({table.key: table}).to_dict()))
    theta = np.zeros(N_FEATURES)
    theta[FEATURE_NAMES.index("log_rank")] = -2.0  # prefers the best player left
    model = LogitMixture(
        components=[Weights.from_vector(theta)],
        log_prior=np.log([0.6, 0.4]),
        autopick=Weights.from_vector(theta * 4),
        name="archetypes",
    )
    save_model(model, folder / "archetypes.json")
    return folder


def serve_projections(fake: FakeSleeperAPI, by_season: Mapping[str, list[Any]]) -> None:
    """Sleeper's season projections: these rows for these seasons, none for others."""

    def answer(request: httpx.Request) -> httpx.Response:
        season = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=by_season.get(season, []))

    fake.router.get(url__startswith=PROJECTIONS_URL).mock(side_effect=answer)


def receive(
    socket: WebSocketTestSession,
    wanted: Callable[[dict[str, Any]], bool],
    deadline: float,
    what: str,
) -> dict[str, Any]:
    """The next wanted message, failing if it comes after ``deadline`` (monotonic).
    Bounded by the number of messages; a channel that goes quiet is stopped by the
    test's own timeout."""
    for _ in range(500):
        message: dict[str, Any] = socket.receive_json()
        if message["type"] in ("adviceUnavailable", "unavailable", "error"):
            raise AssertionError(f"the channel said {message}")
        if wanted(message):
            late = time.monotonic() - deadline
            assert late <= 0, f"{what}: {late:.2f} s past its budget"
            return message
    raise AssertionError(f"{what} never came")


@dataclass
class Turn:
    pick_no: int
    first_advice: float
    """Seconds from the pick before reaching the server to advice for the turn."""
    fresh_advice: float
    """The same, to advice on the turn's own odds."""
    player_key: str
    position: str


def advised_for_turn(
    socket: WebSocketTestSession, version: int, since: float, pick_no: int
) -> tuple[dict[str, Any], float, float]:
    """The advice for board ``version`` on its own odds, with the seconds from
    ``since`` (monotonic) to the first advice for it and to that one."""
    first = receive(
        socket,
        lambda m: m["type"] == "advice" and m["advice"]["engineVersion"] == version,
        since + FIRST_ADVICE_SECONDS,
        f"advice at pick {pick_no}",
    )
    first_at = time.monotonic() - since
    fresh = first
    if first["advice"]["oddsEngineVersion"] != version:
        fresh = receive(
            socket,
            lambda m: (
                m["type"] == "advice"
                and m["advice"]["engineVersion"] == version
                and m["advice"]["oddsEngineVersion"] == version
            ),
            since + FRESH_ADVICE_SECONDS,
            f"advice on fresh odds at pick {pick_no}",
        )
    return fresh, first_at, time.monotonic() - since


def verdict(
    league: League,
    seat: int,
    turns: Sequence[Turn],
    teams: int,
    kept: Sequence[tuple[int, str, str]] = (),
) -> Verdict:
    """The sanity checker's findings on the team the advice drafted, with the players
    it kept: ``(pick number, player key, position)``."""
    result = SeatResult(seat=seat, keepers=len(kept))
    picks = [(t.pick_no, t.player_key, t.position) for t in turns]
    for pick_no, key, position in sorted([*picks, *kept]):
        ref = PlayerRef(
            platform_id=key.removeprefix("sleeper:"),
            player_key=key,
            name=key,
            position=Position(position),
            nfl_team=None,
        )
        result.picks.append(((pick_no - 1) // teams + 1, ref))
    return judge(league, result)


def summary(turns: Sequence[Turn]) -> list[tuple[int, str, float, float]]:
    return [
        (t.pick_no, t.position, round(t.first_advice, 2), round(t.fresh_advice, 2)) for t in turns
    ]


SUMMARY_ENV = "GITHUB_STEP_SUMMARY"
"""The file GitHub Actions shows as a step's summary (Markdown, appended to)."""


def latency_table(title: str, turns: Sequence[Turn], outcome: str) -> str:
    """One replay's turns as Markdown for a CI step summary: the outcome and the
    slowest turn in the open, every turn in a table that folds away."""
    lines = [f"### {_cell(title)}: {_cell(outcome)}", ""]
    budgets = f"Budgets: {FIRST_ADVICE_SECONDS:g} s and {FRESH_ADVICE_SECONDS:g} s."
    if not turns:
        lines += [f"No turn completed. {budgets}", ""]
        return "\n".join(lines) + "\n"
    first = max(turns, key=lambda t: t.first_advice)
    fresh = max(turns, key=lambda t: t.fresh_advice)
    lines += [
        f"{len(turns)} turns. Slowest advice {first.first_advice:.2f} s (pick {first.pick_no}), "
        f"on its own odds {fresh.fresh_advice:.2f} s (pick {fresh.pick_no}). {budgets}",
        "",
        "<details><summary>Every turn</summary>",
        "",
        "| Pick | Took | Advice (s) | On its own odds (s) |",
        "| ---: | --- | ---: | ---: |",
    ]
    lines += [
        f"| {t.pick_no} | {_cell(t.position)} | {t.first_advice:.2f} | {t.fresh_advice:.2f} |"
        for t in turns
    ]
    lines += ["", "</details>", ""]
    return "\n".join(lines) + "\n"


def write_latency_table(path: Path, title: str, turns: Sequence[Turn], outcome: str) -> None:
    with path.open("a", encoding="utf-8") as out:
        out.write(latency_table(title, turns, outcome))


def _cell(text: str) -> str:
    """Text that can't break a Markdown table or let HTML in: one line, no pipes or
    angle brackets, at most 200 characters."""
    flat = " ".join(text.split()).replace("|", "/").replace("<", "(").replace(">", ")")
    return flat if len(flat) <= 200 else flat[:199] + "…"
