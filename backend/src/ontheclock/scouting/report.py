"""The pre-draft scouting report: each leaguemate's habits from the league's past drafts,
and who the model expects them to take in rounds 1-2.

Only habits that **repeat from one season to the next** are shown (the table in
``repeatability.json``, made by :mod:`.repeatability` on the crawl corpus): a measure
appears when its season-to-season correlation passed the bar set before the first run
(r >= 0.3 and the interval's lower end above zero) for the manager's depth of history.
Every other measure is named under "no pattern", with no value, so nobody reads a
one-off as a habit.

Each shown habit is the manager's average over the league's past drafts next to the
average of the rest of the league in the same drafts, with how many drafts it rests on.
With one season of history the report says "low confidence".

People are named by **team name** only (the platform's team name, else "Team N"):
no account or display names, and no league ids. People who asked not to be profiled
(:mod:`ontheclock.privacy`) are left out entirely, and their picks don't count toward
the league's averages either. The in-draft habit lines of the panel
(:mod:`ontheclock.sessions.habits`) read past drafts through the same function
(:func:`~ontheclock.sessions.habits.manager_drafts`).
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from importlib import resources
from typing import Literal

from ontheclock.domain.enums import DraftType
from ontheclock.domain.models import DomainModel
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.live import LikelyPick, UpcomingPickOutlook
from ontheclock.scouting.firsts import FirstPick, first_picks
from ontheclock.scouting.measures import MEASURES, Measure
from ontheclock.scouting.repeatability import passes
from ontheclock.sessions.habits import ManagerDraft, counts, manager_drafts

MAX_SEASONS = 3
"""Past seasons read for a report (the newest)."""
SAME = 0.5
"""Within this many units of the league, a habit reads "about the same"."""

Confidence = Literal["none", "low", "medium", "high"]


class ShownHabit(DomainModel):
    key: str
    label: str
    value: float
    """The manager's average over the drafts that could say."""
    league: float
    """The rest of the league's average in the same drafts."""
    drafts: int
    text: str
    r: float
    """How strongly this habit repeats season to season (the table's correlation)."""


class EarlyPick(DomainModel):
    pick_no: int
    round: int
    likely: tuple[LikelyPick, ...]
    """Likeliest first: the share of simulated drafts in which this pick took him."""


class LeaguemateReport(DomainModel):
    manager_id: str
    team_name: str
    team_slot: int | None = None
    """Draft slot in the coming draft, if the order is set."""
    seasons: int
    """Past seasons of this league the manager drafted in (that count)."""
    confidence: Confidence
    confidence_text: str
    habits: tuple[ShownHabit, ...] = ()
    no_pattern: tuple[str, ...] = ()
    """Measures not shown, because they don't repeat year to year."""
    early_picks: tuple[EarlyPick, ...] = ()
    past_firsts: tuple[FirstPick, ...] = ()
    """Whom they took first in each past season, newest first (never saved without
    consent: see :mod:`ontheclock.scouting.store`)."""


class UnusedDraft(DomainModel):
    """A past season whose draft was read but says nothing about habits."""

    season: str
    why: Literal["auction", "incomplete"]


class ScoutingReport(DomainModel):
    platform: str
    seasons_read: tuple[str, ...]
    """The past seasons of the league the report read, newest first."""
    teams: int
    """Teams in the coming draft (picks per round)."""
    leaguemates: tuple[LeaguemateReport, ...]
    early_rounds: int = 0
    """Rounds of predicted picks (0: none, see ``notes``)."""
    open_picks: tuple[EarlyPick, ...] = ()
    """Round 1 while the draft order isn't set: who tends to go at each pick, for no team.
    Empty once it is set (the teams' own ``early_picks`` say it then)."""
    notes: tuple[str, ...] = ()
    unused: tuple[UnusedDraft, ...] = ()
    """Seasons read and left out, newest first (see :func:`~ontheclock.sessions.habits.counts`)."""
    method: str = ""
    read_at: datetime | None = None
    """When the extension sent the league (ESPN only: Sleeper reports are made on
    request)."""
    season: int | None = None
    """The season of the league page it was sent from (ESPN only; ``None``: an older
    read)."""
    last_season: bool = False
    """Made from last season's copy of the league (ESPN only): the newer read has run out."""


@dataclass(frozen=True)
class Leaguemate:
    """A team of the coming draft, and the key its past drafts are stored under."""

    manager_id: str
    account: str | None
    team_name: str | None = None
    slot: int | None = None


# ------------------------------------------------------------------ the table


@cache
def _table() -> dict[str, dict[str, tuple[float, float]]]:
    text = resources.files("ontheclock.scouting").joinpath("repeatability.json").read_text()
    raw = json.loads(text)
    return {
        history: {row["key"]: (float(row["r"]), float(row["low"])) for row in rows}
        for history, rows in raw["tables"].items()
    }


def table_for(seasons: int) -> dict[str, tuple[float, float]]:
    """The repeatability rows (key -> (r, low)) for ``seasons`` of history: the deepest
    table made that is not deeper than the history (a longer history only repeats
    better)."""
    tables = _table()
    depths = sorted(int(h) for h in tables)
    usable = [d for d in depths if d <= max(seasons, 1)]
    return tables[str(usable[-1] if usable else depths[0])]


def shown_measures(seasons: int, measures: Sequence[Measure] = MEASURES) -> list[Measure]:
    """The measures a report shows for ``seasons`` of history, in the report's order."""
    table = table_for(seasons)
    return [m for m in measures if m.key in table and passes(*table[m.key])]


# ------------------------------------------------------------------- wording


def _rounds(value: float) -> str:
    return f"round {value:.1f}"


def habit_text(key: str, value: float, league: float, drafts: int) -> str:
    noun = "draft" if drafts == 1 else "drafts"
    if key == "adp_gap":
        if value - league > SAME / 2:
            lead = "Reaches ahead of ADP more than the league"
        elif league - value > SAME / 2:
            lead = "Lets players fall past ADP more than the league"
        else:
            lead = "Picks close to ADP, like the league"
        detail = f"{value:+.1f} rounds vs ADP in rounds 1-8 (league {league:+.1f})"
        return f"{lead}: {detail}, {drafts} {noun}"
    what = {"first_k": "kicker", "first_def": "D/ST", "first_qb": "QB", "first_te": "TE"}
    if key in what:
        if value < league - SAME:
            lead = f"Takes a {what[key]} earlier than the league"
        elif value > league + SAME:
            lead = f"Takes a {what[key]} later than the league"
        else:
            lead = f"Takes a {what[key]} about when the league does"
        return f"{lead}: {_rounds(value)} vs {_rounds(league)}, {drafts} {noun}"
    return f"{value:.1f} (league {league:.1f}), {drafts} {noun}"


def _confidence(seasons: int) -> tuple[Confidence, str]:
    if seasons == 0:
        return "none", "No past drafts in this league"
    if seasons == 1:
        return "low", "1 season: low confidence"
    if seasons == 2:
        return "medium", "2 seasons: medium confidence"
    return "high", f"{seasons} seasons"


# ------------------------------------------------------------------ the report


def _sides(
    drafts: Sequence[CorpusDraft], book: AdpBook | None, excluded: Collection[str]
) -> list[dict[str, ManagerDraft]]:
    """Per past draft (newest first, one per season): account -> side, excluded
    accounts and unknown managers left out."""
    out: list[dict[str, ManagerDraft]] = []
    seasons: set[str] = set()
    for draft in sorted(drafts, key=lambda d: (d.season, d.start_week or ""), reverse=True):
        if draft.season in seasons:
            continue
        sides = {}
        for slot, side in manager_drafts(draft, book).items():
            account = draft.team_managers.get(slot)
            if account and account not in excluded:
                sides[account] = side
        if sides:
            seasons.add(draft.season)
            out.append(sides)
        if len(out) >= MAX_SEASONS:
            break
    return out


def _unused(drafts: Sequence[CorpusDraft]) -> tuple[UnusedDraft, ...]:
    """Each season none of whose drafts counts, with why its newest one doesn't."""
    used = {d.season for d in drafts if counts(d)}
    out: dict[str, UnusedDraft] = {}
    for draft in sorted(drafts, key=lambda d: (d.season, d.start_week or ""), reverse=True):
        if draft.season in used or draft.season in out:
            continue
        why: Literal["auction", "incomplete"] = (
            "auction" if draft.draft_type is DraftType.AUCTION else "incomplete"
        )
        out[draft.season] = UnusedDraft(season=draft.season, why=why)
    return tuple(out.values())[:MAX_SEASONS]


def _habit(
    measure: Measure, account: str, drafts: Sequence[dict[str, ManagerDraft]], r: float
) -> ShownHabit | None:
    mine: list[float] = []
    league: list[float] = []
    keeper_only = measure.keeper_only
    for sides in drafts:
        if keeper_only and not any(s.kept for s in sides.values()):
            continue
        side = sides.get(account)
        value = measure.read(side) if side is not None else None
        others = [measure.read(s) for a, s in sides.items() if a != account]
        said = [v for v in others if v is not None]
        if value is None or not said:
            continue
        mine.append(value)
        league.append(sum(said) / len(said))
    if not mine:
        return None
    value, rest = sum(mine) / len(mine), sum(league) / len(league)
    return ShownHabit(
        key=measure.key,
        label=measure.label,
        value=round(value, 2),
        league=round(rest, 2),
        drafts=len(mine),
        text=habit_text(measure.key, value, rest, len(mine)),
        r=r,
    )


def _early(outlook: Iterable[UpcomingPickOutlook], teams: int) -> dict[str, list[EarlyPick]]:
    out: dict[str, list[EarlyPick]] = {}
    for pick in outlook:
        out.setdefault(pick.manager_id, []).append(
            EarlyPick(
                pick_no=pick.pick_no, round=(pick.pick_no - 1) // teams + 1, likely=pick.likely
            )
        )
    return out


def build_report(
    platform: str,
    leaguemates: Sequence[Leaguemate],
    drafts: Sequence[CorpusDraft],
    book: AdpBook | None,
    *,
    excluded: Collection[str] = (),
    early: Sequence[UpcomingPickOutlook] = (),
    early_rounds: int = 0,
    open_picks: Sequence[UpcomingPickOutlook] = (),
    notes: Sequence[str] = (),
) -> ScoutingReport:
    """The report for the teams of a coming draft. ``drafts`` are the league's past
    drafts with managers under the same keys as ``Leaguemate.account``; ``excluded``
    are accounts that asked not to be profiled (never shown, never counted)."""
    past = _sides(drafts, book, excluded)
    firsts = first_picks(drafts, excluded)
    teams = len(leaguemates)
    early_by = _early(early, teams) if teams else {}
    out = []
    for mate in leaguemates:
        if mate.account is not None and mate.account in excluded:
            continue  # never shown
        mine = [sides for sides in past if mate.account and mate.account in sides]
        seasons = len(mine)
        confidence, said = _confidence(seasons)
        habits: list[ShownHabit] = []
        hidden: list[str] = []
        if seasons:
            table = table_for(seasons)
            shown = {m.key for m in shown_measures(seasons)}
            for measure in MEASURES:
                habit = (
                    _habit(measure, mate.account or "", past, table[measure.key][0])
                    if measure.key in shown
                    else None
                )
                if habit is not None:
                    habits.append(habit)
                elif measure.key in table and not (
                    measure.keeper_only and not any(s.kept for d in past for s in d.values())
                ):
                    hidden.append(measure.label)
        out.append(
            LeaguemateReport(
                manager_id=mate.manager_id,
                team_name=(mate.team_name or "").strip() or f"Team {mate.slot or mate.manager_id}",
                team_slot=mate.slot,
                seasons=seasons,
                confidence=confidence,
                confidence_text=said,
                habits=tuple(habits),
                no_pattern=tuple(hidden),
                early_picks=tuple(early_by.get(mate.manager_id, ())),
                past_firsts=firsts.get(mate.account or "", ()),
            )
        )
    out.sort(key=lambda m: (m.team_slot is None, m.team_slot or 0, m.team_name))
    seasons_read = tuple(next(iter(sides.values())).season for sides in past)
    return ScoutingReport(
        platform=platform,
        seasons_read=seasons_read,
        teams=teams,
        leaguemates=tuple(out),
        early_rounds=early_rounds if early else 0,
        open_picks=tuple(
            EarlyPick(pick_no=p.pick_no, round=1, likely=p.likely) for p in open_picks
        ),
        notes=tuple(notes),
        unused=_unused(drafts),
        method=METHOD,
    )


def with_early(
    report: ScoutingReport,
    seats: Mapping[str, int] | None,
    early: Sequence[UpcomingPickOutlook],
    rounds: int,
) -> ScoutingReport:
    """``report`` with the coming draft's predicted picks. ``seats``: each team's first-round
    spot (``None``: the order isn't set, and ``early`` is round 1 by pick, for no team)."""
    if seats is None:
        open_picks = tuple(EarlyPick(pick_no=p.pick_no, round=1, likely=p.likely) for p in early)
        return report.model_copy(update={"open_picks": open_picks, "early_rounds": rounds})
    by_team = _early(early, report.teams)
    mates = [
        mate.model_copy(
            update={
                "team_slot": seats.get(mate.manager_id),
                "early_picks": tuple(by_team.get(mate.manager_id, ())),
            }
        )
        for mate in report.leaguemates
    ]
    mates.sort(key=lambda m: (m.team_slot is None, m.team_slot or 0, m.team_name))
    return report.model_copy(update={"leaguemates": tuple(mates), "early_rounds": rounds})


METHOD = (
    "Habits are shown only if they repeat from one season to the next in the same "
    "league (correlation 0.3 or more on about 870 Sleeper leagues). The rest are listed "
    "as no pattern. Predicted picks come from the pick model with each manager's past "
    "drafts as a starting point; live picks override them."
)
