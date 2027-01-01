"""The last ESPN scouting report per person and league, kept in memory only (like the
ESPN report cards, :class:`ontheclock.transactions.store.CardStore`): ESPN past drafts
reach the server only from the extension, so the dashboard shows what it last sent. A
restart forgets the report until the extension sends the league again. Only the report
is kept (team names, habits and each team's first picks of past seasons), with each
team's starting style for practice drafts (numbers only), never the drafts; deleting an
account forgets it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from ontheclock.config import MAX_ACCOUNTS_LIMIT
from ontheclock.keep_seconds import WEEK_SECONDS
from ontheclock.league_memory import LeagueMemory
from ontheclock.scouting.report import ScoutingReport
from ontheclock.scouting.styles import TeamStyles

KEEP_SECONDS = WEEK_SECONDS
MAX_LEAGUES_PER_CALLER = 10
MAX_CALLERS = MAX_ACCOUNTS_LIMIT


class _Kept(NamedTuple):
    at: float
    report: ScoutingReport
    keep: float
    styles: TeamStyles | None
    likely: dict[object, ScoutingReport]
    """The report with likely picks, by what it was made from (one kept)."""
    managers: Mapping[str, tuple[int, str]]
    """Each manager's keyed hash (as the shared drafts store them) to their team now:
    number and name. In memory only, never in the saved copy."""


class ReportStore(LeagueMemory[_Kept]):
    def _limits(self) -> tuple[int, int]:
        return MAX_LEAGUES_PER_CALLER, MAX_CALLERS

    def put(
        self,
        caller: str,
        league_id: str,
        report: ScoutingReport,
        age: float = 0.0,
        keep: float = WEEK_SECONDS,
        styles: TeamStyles | None = None,
        managers: Mapping[str, tuple[int, str]] | None = None,
    ) -> None:
        at = self._monotonic() - age
        self._keep(caller, league_id, _Kept(at, report, keep, styles, {}, managers or {}))

    def likely(self, caller: str, league_id: str, made_from: object) -> ScoutingReport | None:
        kept = self._entry(caller, league_id)
        return None if kept is None else kept.likely.get(made_from)

    def keep_likely(
        self, caller: str, league_id: str, made_from: object, report: ScoutingReport
    ) -> None:
        kept = self._entry(caller, league_id)
        if kept is not None:
            kept.likely.clear()
            kept.likely[made_from] = report

    def styles(self, caller: str, league_id: str) -> TeamStyles | None:
        """The league's teams' starting styles, kept beside its report."""
        kept = self._entry(caller, league_id)
        return None if kept is None else kept.styles

    def managers(self, caller: str, league_id: str) -> Mapping[str, tuple[int, str]]:
        """Who is who in the league now; empty until the extension sends it again."""
        kept = self._entry(caller, league_id)
        return {} if kept is None else kept.managers

    def get(self, caller: str, league_id: str) -> ScoutingReport | None:
        kept = self._entry(caller, league_id)
        return None if kept is None else kept.report
