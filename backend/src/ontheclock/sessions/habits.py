"""Leaguemates' habits in words, from their past drafts: what the panel shows next to
each opponent ("Takes a QB early: 2 of 2 past drafts").

The pick model already uses the same past drafts, as each manager's starting style
(:mod:`ontheclock.prediction.priors`). That is a set of probabilities nobody can read,
so this module says in plain words what those drafts show. It changes no prediction.

A habit is named only when it held in at least half of the manager's past drafts that
count (snake or linear, finished, of a kind the models know), and the line says in how
many, so one draft reads as one draft. People change strategy between years: the words
describe what they did, and the live picks are what the predictions follow.

Habits (each from the manager's own picks, kept players left out):

* **QB early**: the first QB in rounds 1-3 (one-QB leagues; in superflex everybody
  does). **Waits on QB**: no QB before round 9 (one-QB leagues).
* **TE early**: the first TE in rounds 1-3.
* **RB-heavy / WR-heavy start**: at least 3 RBs, or at least 4 WRs, in rounds 1-5.
* **K or D/ST early**: a kicker or defense with more than three rounds still to go.
* **Reaches**: at least 3 picks in rounds 1-8 taken a round and a half or more
  before the player's ADP (in that draft's season and scoring), which most managers
  rarely do.

Excluded accounts (:mod:`ontheclock.privacy`) get no habits, and nothing is stored.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ontheclock.domain.enums import DraftType, Position, RosterSlot
from ontheclock.domain.models import DraftContext
from ontheclock.prediction.adp import REFERENCE_TEAMS
from ontheclock.prediction.corpus import CorpusDraft, CorpusPick
from ontheclock.prediction.dataset import AdpBook
from ontheclock.prediction.priors import HistoryReport

MAX_HABITS = 3
EARLY_ROUNDS = 3
"""A QB or TE this early is an early one."""
LATE_QB_ROUND = 9
OPENING_ROUNDS = 5
REACH_ROUNDS = 8
REACH_IN_ROUNDS = 1.5
"""A pick this many rounds (or more) before the player's ADP is a reach."""
MIN_REACHES = 3
K_DEF_ROUNDS_LEFT = 3


@dataclass(frozen=True)
class ManagerDraft:
    """One manager's side of one past draft: what the habits here and the pre-draft
    scouting report (:mod:`ontheclock.scouting`) both read."""

    picks: tuple[CorpusPick, ...]
    """The manager's own picks, in order, kept players left out."""
    rounds: int
    teams: int
    superflex: bool
    adp: Mapping[str, float]
    """ADP in this draft's picks (scaled to its teams), by player id; may be empty."""
    kept: tuple[CorpusPick, ...] = ()
    """The manager's kept players (keeper leagues), in pick order."""
    has_kicker: bool = True
    """Whether the lineup has a kicker slot (a K pick means something only then)."""
    has_defense: bool = True
    season: str = ""


_Draft = ManagerDraft


Check = Callable[[ManagerDraft], bool | None]
"""Whether a draft shows the habit; ``None`` if the draft can't say (it doesn't count)."""


def _first_round(draft: ManagerDraft, position: Position) -> int | None:
    return next((p.round for p in draft.picks if p.position is position), None)


def _qb_early(draft: ManagerDraft) -> bool | None:
    if draft.superflex:
        return None
    first = _first_round(draft, Position.QB)
    return first is not None and first <= EARLY_ROUNDS


def _qb_late(draft: ManagerDraft) -> bool | None:
    if draft.superflex or draft.rounds < LATE_QB_ROUND:
        return None
    first = _first_round(draft, Position.QB)
    return first is None or first >= LATE_QB_ROUND


def _te_early(draft: ManagerDraft) -> bool | None:
    first = _first_round(draft, Position.TE)
    return first is not None and first <= EARLY_ROUNDS


def _opening(draft: ManagerDraft, position: Position, at_least: int) -> bool | None:
    opening = [p for p in draft.picks if p.round <= OPENING_ROUNDS]
    if len(opening) < OPENING_ROUNDS:
        return None
    return sum(p.position is position for p in opening) >= at_least


def _kicker_early(draft: ManagerDraft) -> bool | None:
    last = draft.rounds - K_DEF_ROUNDS_LEFT
    return any(p.position in (Position.K, Position.DEF) and p.round < last for p in draft.picks)


def _reaches(draft: ManagerDraft) -> bool | None:
    if not draft.adp:
        return None
    margin = REACH_IN_ROUNDS * draft.teams
    early = [p for p in draft.picks if p.round <= REACH_ROUNDS and p.player_id in draft.adp]
    if len(early) < REACH_ROUNDS // 2:
        return None
    reaches = sum(draft.adp[p.player_id] - p.pick_no >= margin for p in early)
    return reaches >= MIN_REACHES


HABITS: tuple[tuple[str, Check], ...] = (
    ("Takes a QB early", _qb_early),
    ("Waits on QB", _qb_late),
    ("Takes a TE early", _te_early),
    ("Starts RB-heavy", lambda d: _opening(d, Position.RB, 3)),
    ("Starts WR-heavy", lambda d: _opening(d, Position.WR, 4)),
    ("Reaches for players", _reaches),
    ("Takes a K or D/ST early", _kicker_early),
)


def _adp(draft: CorpusDraft, book: AdpBook | None) -> dict[str, float]:
    table = book.table_for(draft) if book is not None else None
    if table is None:
        return {}
    scale = draft.teams / REFERENCE_TEAMS
    return {entry.player_id: entry.adp * scale for entry in table.entries}


def counts(draft: CorpusDraft) -> bool:
    """Whether a past draft says anything about habits: a finished snake or linear one."""
    return draft.draft_type in (DraftType.SNAKE, DraftType.LINEAR) and draft.is_complete


def manager_drafts(
    draft: CorpusDraft, book: AdpBook | None, slots: Collection[int] | None = None
) -> dict[int, ManagerDraft]:
    """Each team's side of ``draft`` by draft slot (only ``slots``, if given). Empty for
    a draft that doesn't count (:func:`counts`). The one reader of past drafts for the
    in-draft habits and the pre-draft scouting report."""
    if not counts(draft):
        return {}
    adp = _adp(draft, book)
    lineup = draft.lineup
    out: dict[int, ManagerDraft] = {}
    for slot in range(1, draft.teams + 1):
        if slots is not None and slot not in slots:
            continue
        mine = [p for p in draft.picks if p.team == slot]
        out[slot] = ManagerDraft(
            picks=tuple(p for p in mine if not p.is_keeper),
            rounds=draft.rounds,
            teams=draft.teams,
            superflex=draft.superflex,
            adp=adp,
            kept=tuple(p for p in mine if p.is_keeper),
            has_kicker=bool(lineup.get(RosterSlot.K)),
            has_defense=bool(lineup.get(RosterSlot.DEF)),
            season=draft.season,
        )
    return out


def _drafts_of(
    drafts: Iterable[CorpusDraft], accounts: Collection[str], book: AdpBook | None
) -> dict[str, list[ManagerDraft]]:
    out: dict[str, list[ManagerDraft]] = {}
    for draft in drafts:
        slots = {
            slot: account
            for slot, account in draft.team_managers.items()
            if account and account in accounts
        }
        if not slots:
            continue
        for slot, side in manager_drafts(draft, book, slots).items():
            out.setdefault(slots[slot], []).append(side)
    return out


def habits_of(drafts: Sequence[ManagerDraft]) -> tuple[str, ...]:
    """The habits that held in at least half of the drafts that could say, with counts."""
    found: list[tuple[float, str]] = []
    for name, check in HABITS:
        said = [result for result in (check(d) for d in drafts) if result is not None]
        held = sum(said)
        if said and held * 2 >= len(said):
            noun = "past draft" if len(said) == 1 else "past drafts"
            found.append((held / len(said), f"{name}: {held} of {len(said)} {noun}"))
    found.sort(key=lambda item: -item[0])  # stable: equal shares keep the list's order
    return tuple(text for _, text in found[:MAX_HABITS])


def with_habits(
    report: HistoryReport,
    context: DraftContext,
    drafts: Iterable[CorpusDraft],
    book: AdpBook | None,
    exclude: Collection[str] = (),
) -> HistoryReport:
    """``report`` with each matched manager's habits (the report's managers are by team;
    ``drafts`` hold account keys, as the live readers pass them)."""
    account_of = {
        m.platform_id: m.user_id for m in context.managers if m.user_id and m.user_id not in exclude
    }
    by_account = _drafts_of(drafts, set(account_of.values()), book)
    managers = []
    for start in report.managers:
        account = account_of.get(start.manager_id)
        found = habits_of(by_account.get(account, [])) if account else ()
        managers.append(start.model_copy(update={"habits": found}) if found else start)
    return report.model_copy(update={"managers": tuple(managers)})
