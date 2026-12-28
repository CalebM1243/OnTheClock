"""Which of a playoff week's games were for the title, and who won it (issue #2498).

Read off the bracket Playoff odds drew (:mod:`ontheclock.playoffodds.rounds`): games are
matched by week and by the two teams, never by their place in a list, so byes and
reseeding change nothing. The final's winner is the recap's own, which has the corrected
scores. Without a sure match nothing is said. Pure: no I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from ontheclock.playoffodds.rounds import BracketRound
from ontheclock.story.builtin import CHAT_LIMIT, PAGE_NAME_LIMIT, Recap, short_names
from ontheclock.story.facts import ChopTeam, GameFacts, WeekFacts

__all__ = ["Mark", "TitleRace", "title_race", "titled"]

Mark = Literal["final", "semifinal", "quarterfinal", "round", "out"]
"""``round``: an earlier round without a name; ``out``: a game outside the title race."""

MARKS: dict[str, Mark] = {
    "final": "final",
    "semifinals": "semifinal",
    "quarterfinals": "quarterfinal",
}
"""The bracket's names for its rounds -> a game's mark."""


@dataclass(frozen=True, slots=True)
class TitleRace:
    marks: tuple[Mark, ...]
    """One per game of the week, in the games' order."""
    champion: ChopTeam | None
    """Said once the final is decided."""


def title_race(rounds: Sequence[BracketRound], facts: WeekFacts) -> TitleRace | None:
    """``None``: the week is in no round of the bracket, or none of its games is one of
    that round's."""
    if not facts.playoff or facts.guillotine:
        return None
    now = next((r for r in rounds if facts.week in r.weeks), None)
    if now is None:
        return None
    pairs = {
        frozenset((g.a.team, g.b.team)): g.winner
        for g in now.games
        if g.b is not None and g.a.team is not None and g.b.team is not None
    }
    marks: list[Mark] = []
    champion = None
    for game in facts.games:
        pair = frozenset((game.first.team, game.second.team))
        mark: Mark = "out" if pair not in pairs else MARKS.get(now.name, "round")
        marks.append(mark)
        if mark == "final":
            champion = _champion(game, pairs[pair])
    if all(mark == "out" for mark in marks):
        return None
    return TitleRace(tuple(marks), champion)


def _champion(game: GameFacts, drawn: int | None) -> ChopTeam | None:
    """The final's winner by the recap's scores; a tie goes as the bracket has it. None
    after the first week of two, and when the scores alone can't say."""
    if game.half == 1 or game.unsure:
        return None
    winner = game.winner if game.winner is not None else drawn
    side = next((s for s in (game.first, game.second) if s.team == winner), None)
    return None if side is None else ChopTeam(side.team, side.name, side.points)


def titled(recap: Recap, facts: WeekFacts, race: TitleRace) -> Recap:
    """The recap with the title game first and the champion at the head of its copies, and
    each semifinal's winner said to go to the final."""
    names = short_names(facts, PAGE_NAME_LIMIT)
    champion = race.champion
    won = None if champion is None else f"{names[champion.team]} won the title"
    games = []
    chat = recap.chat.split("\n")
    for text in recap.games:
        game, mark = facts.games[text.game], race.marks[text.game]
        headline, words = text.headline, text.text
        if mark == "final" and won is not None:
            headline = won
        elif mark == "semifinal" and game.winner is not None:
            words = f"{words} {names[game.winner]} goes to the final."
        label = {"final": "Title game", "semifinal": "Semifinal"}.get(mark)
        if label is not None:
            chat = [
                f"{label}: {line.removeprefix(f'{text.headline}: ')}"
                if line.startswith(f"{text.headline}: ")
                else line
                for line in chat
            ]
        games.append(replace(text, headline=headline, text=words))
    games.sort(key=lambda t: race.marks[t.game] != "final")
    if won is None:
        return replace(recap, games=tuple(games), chat=_fit(chat))
    chat[1:1] = [won]
    ai = recap.ai.replace("--- league facts ---\n", f"--- league facts ---\nFact: {won}\n", 1)
    return replace(recap, headline=won, games=tuple(games), chat=_fit(chat), ai=ai)


def _fit(lines: list[str]) -> str:
    """The group chat copy again within its limit, the last lines going first."""
    while len("\n".join(lines)) > CHAT_LIMIT and len(lines) > 2:
        lines = lines[:-1]
    return "\n".join(lines)[:CHAT_LIMIT]
