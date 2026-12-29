"""The facts of one finished week of a league (docs/STORY.md). Read-only.

* ``GET /api/v1/sleeper/leagues/{league_id}/story?week=N``: a Sleeper league, read by the
  server (the same read as the report card).
* ``GET /api/v1/espn/leagues/{league_id}/story?week=N``: an ESPN league from the history
  the extension last sent (the report card's upload).

Only a finished week gets an answer. Teams are named by the name their manager gave them
("Team N" without one), never by an account or member name.
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field

from ontheclock.adapters.errors import (
    NotFoundError,
    PlatformUnavailableError,
    UnexpectedPayloadError,
)
from ontheclock.api import playoff_odds, rivalries, transactions, waivers
from ontheclock.api.league_names import own_team
from ontheclock.api.look_back import history_is_current
from ontheclock.api.security import bearer, limit_client, require_token, same_origin
from ontheclock.api.transactions import OMITTED_WHEN_OFF
from ontheclock.api.waivers import _caller_key, league_place
from ontheclock.domain.models import DomainModel
from ontheclock.features import RECAP_AI, feature_on
from ontheclock.league_copies import Kind, restored
from ontheclock.playoffodds.rounds import BracketRound
from ontheclock.playoffodds.service import OddsNotReadyError, OddsService
from ontheclock.playoffodds.title import BracketReport
from ontheclock.rivalry.compute import Game
from ontheclock.rivalry.service import RivalriesNotReadyError, RivalryService
from ontheclock.story.builtin import recap_of
from ontheclock.story.facts import StoryBook, WeekFacts, with_history
from ontheclock.story.last_week import (
    GotThrough,
    LastWeek,
    got_through,
    last_week_of,
    next_kickoff,
    told,
)
from ontheclock.story.last_week_read import last_result
from ontheclock.story.title_race import Mark, title_race, titled
from ontheclock.story.writer import Ask, State, StoryWriter, Style
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError
from ontheclock.transactions.store import CardStore, KeptCard
from ontheclock.usage.features import ON_THE_WAY, Feature, counts_as, not_counted
from ontheclock.waivers.season_end import LAST_NFL_WEEK
from ontheclock.waivers.service import WaiverService

router = APIRouter(
    prefix="/api/v1",
    tags=["week story"],
    dependencies=[Depends(require_token), Depends(limit_client)],
)


class StoryPlayerLineOut(DomainModel):
    name: str
    position: str | None
    points: float
    player_id: str | None = None
    nfl_team: str | None = None
    """His team now, for his picture; absent for the bench."""


class StorySwapOut(DomainModel):
    out: StoryPlayerLineOut
    into: StoryPlayerLineOut
    gain: float
    flips: bool
    """The side lost (or tied) and this change alone makes it win."""


class StoryRecordOut(DomainModel):
    wins: int
    losses: int
    ties: int


class StorySideOut(DomainModel):
    team: int
    name: str
    points: float
    record: StoryRecordOut | None
    """After the week, regular season only (a weekly median game included)."""
    starters: list[StoryPlayerLineOut]
    bench: list[StoryPlayerLineOut]
    best_points: float | None
    """The best legal lineup from the roster, in hindsight; absent: no lineup known."""
    left_on_bench: float | None
    best_lineup_wins: bool
    swap: StorySwapOut | None
    above_median: bool | None = None


class StorySeriesOut(DomainModel):
    first_wins: int
    second_wins: int
    ties: int
    run_before: int
    """Meetings in a row the first side had won (positive) or lost (negative) going in."""
    run_after: int
    ended_run: int
    """Meetings in a row the loser had won before this game ended it."""


class StoryGameOut(DomainModel):
    week: int
    playoff: bool
    first: StorySideOut
    """The winner; with a tie, the lower-numbered team."""
    second: StorySideOut
    winner: int | None
    margin: float
    series: StorySeriesOut | None = None
    half: Literal[1, 2] | None = None
    """One week of a two-week playoff matchup: see :class:`GameFacts`."""
    total_first: float | None = None
    total_second: float | None = None
    unsure: bool = Field(
        default=False, exclude_if=lambda v: not v, json_schema_extra=OMITTED_WHEN_OFF
    )
    """A two-week matchup that only its totals can be told by."""
    title_race: Mark | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """A playoff game's place in the title race; left out when the bracket doesn't say."""


class StoryAwardEntryOut(DomainModel):
    team: int
    name: str
    points: float
    player: str | None = None
    count: int | None = None
    player_id: str | None = None
    nfl_team: str | None = None


class StoryAwardOut(DomainModel):
    kind: str
    entries: list[StoryAwardEntryOut]
    """Every team tied for the award."""


class StoryTeamLineOut(DomainModel):
    team: int
    name: str
    points: float | None
    record: StoryRecordOut | None
    points_for: float | None
    expected_wins: float | None
    luck: float | None
    rank: int | None
    previous_rank: int | None
    race: str | None
    """"in" / "out": the playoffs are certain / out of reach on wins alone."""


class StoryNextGameOut(DomainModel):
    first: int
    second: int
    first_name: str
    second_name: str
    first_record: StoryRecordOut | None
    second_record: StoryRecordOut | None
    series: StorySeriesOut | None = None


class StoryChopTeamOut(DomainModel):
    team: int
    name: str
    points: float | None


class StoryChopFinishOut(DomainModel):
    team: int
    place: int
    of: int
    out_week: int | None
    name: str = ""


class StoryMentionOut(DomainModel):
    name: str
    """As the sentence writes it."""
    player_id: str


class GameTextOut(DomainModel):
    game: int
    """Index into ``games``."""
    situation: str
    headline: str
    text: str
    players: list[StoryMentionOut] = Field(default_factory=list)
    """The players ``text`` names, for their views; empty for a written one."""


class RecapOut(DomainModel):
    """The built-in recap (no model, no cost): sentences filled from the week's facts."""

    headline: str
    games: list[GameTextOut]
    """The lead game first, then the others."""
    awards: list[str]
    watch: str | None
    """The game to watch next week."""
    chat: str
    """Plain text for the league's group chat, under 700 characters."""
    ai: str
    """The facts and instructions, to paste into an assistant the person already uses."""
    lead: str | None = None
    """A guillotine week's news: who went out, or who is the last one standing."""
    record: str | None = None
    """A league record set this week."""


def _placed(facts: WeekFacts, team: int | None) -> bool:
    """A knocked-out team has no line in the last week's table, but it has a place."""
    return any(x.team == team for x in facts.table) or any(f.team == team for f in facts.finishes)


class StoryLastWeekOut(DomainModel):
    """How the asking person's own last week ended (:mod:`ontheclock.story.last_week`)."""

    points: float
    opponent_points: float
    won: bool | None
    """``None``: a tie."""
    until: datetime
    """The next week's first kickoff: from then on it is old news."""


class StoryGotThroughOut(DomainModel):
    """A guillotine week the asking person's team is still in after."""

    points: float
    out_name: str
    """Who the platform marks out; the lowest scorer of them when two went."""
    out_points: float
    until: datetime
    """The next week's first kickoff."""


class LastWeekAnswer(DomainModel):
    """What This week says of the week before, without the rest of its story."""

    week: int | None = None
    last_week: StoryLastWeekOut | None = None
    """``None``: no result of the asking person's own to tell, or not certain."""
    got_through: StoryGotThroughOut | None = None


class WrittenGameOut(DomainModel):
    game: int
    """Index into ``games`` of the story."""
    headline: str
    text: str


class WrittenOut(DomainModel):
    """Claude's version (docs/STORY.md). A part that is ``None``, and a game not listed,
    is shown with the built-in sentences."""

    state: State
    style: Style | None
    headline: str | None = None
    games: list[WrittenGameOut] = Field(default_factory=list)
    watch: str | None = None
    chat: str | None = None


class WeekStory(DomainModel):
    season: int
    week: int
    finished_weeks: list[int]
    playoff: bool
    regular_weeks: int
    games: list[StoryGameOut]
    """Closest game first."""
    idle: list[int]
    awards: list[StoryAwardOut]
    table: list[StoryTeamLineOut]
    """Every team, best power rank first."""
    median: float | None
    next_games: list[StoryNextGameOut]
    playoff_teams: int | None
    playoff_scores_known: bool
    guillotine: bool
    knocked_out: list[StoryChopTeamOut] = Field(default_factory=list)
    """Guillotine leagues: the teams the platform marks out this week."""
    teams_left: int | None = None
    champion: StoryChopTeamOut | None = None
    finishes: list[StoryChopFinishOut] = Field(default_factory=list)
    """A guillotine league's last week: where every team came, as far as it is known."""
    recap: RecapOut
    read_at: datetime | None = None
    title_winner: StoryChopTeamOut | None = Field(
        default=None, exclude_if=lambda v: v is None, json_schema_extra=OMITTED_WHEN_OFF
    )
    """The champion of a playoff league, in the week the final is decided."""
    mine: int | None = None
    """The asking person's team, when known (worked out for each ask, never kept)."""
    last_week: StoryLastWeekOut | None = None
    """``None``: not the newest week, not certain, or no game of the asking person's."""
    got_through: StoryGotThroughOut | None = None
    """Guillotine leagues, in place of ``last_week``: only once someone else is marked out."""
    written: WrittenOut | None = None
    """``None``: the server writes no recaps (the switch is off)."""

    @classmethod
    def of(
        cls, facts: WeekFacts, book: StoryBook, read_at: datetime | None, mine: int | None
    ) -> WeekStory:
        told = dataclasses.asdict(facts)
        del told["records_fell"]  # said by the recap's own line
        return cls.model_validate(
            {
                **told,
                "finished_weeks": book.finished,
                "recap": dataclasses.asdict(recap_of(facts)),
                "read_at": read_at,
                "mine": mine if _placed(facts, mine) else None,
            }
        )


@contextmanager
def sleeper_words() -> Iterator[None]:
    """What went wrong with a Sleeper read, as the page's answer."""
    try:
        yield
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionsNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except UnexpectedPayloadError as exc:
        raise HTTPException(
            status_code=502, detail="Sleeper sent something we can't read. Try again in a minute."
        ) from exc
    except PlatformUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail="Sleeper isn't answering right now. Try again in a minute."
        ) from exc


TWO_WEEK_RECAP = (
    "The recap covers one week (two in the playoffs), and some of this league's matchups "
    "last longer."
)
"""An ESPN league with a regular-season matchup over a week, or a playoff one over two: the
only card kept without a story. The page shows this sentence as it is
(``noRecapSentence`` in ``clients/src/league/season-over.ts``)."""


def choose(card: Card, week: int | None) -> WeekFacts:
    """The facts of ``week`` (the last finished one by default), or a 409 saying why
    there are none: a week is never half told."""
    book = card.story
    if book is None:
        raise HTTPException(status_code=409, detail=TWO_WEEK_RECAP)
    if not book.weeks:
        raise HTTPException(status_code=409, detail="no week of this league has finished yet")
    wanted = week if week is not None else max(book.weeks)
    facts = book.weeks.get(wanted)
    if facts is None:
        raise HTTPException(
            status_code=409,
            detail=f"week {wanted} has no recap: it is not finished, or nothing was scored in it",
        )
    return facts


def _raced(story: WeekStory, facts: WeekFacts, rounds: Sequence[BracketRound]) -> WeekStory:
    """The story with the title race told, when the bracket says which games were for it.
    A best ball league keeps the recap it had."""
    race = title_race(rounds, facts)
    if race is None:
        return story
    games = [
        game.model_copy(update={"title_race": mark})
        for game, mark in zip(story.games, race.marks, strict=True)
    ]
    champion = race.champion
    recap = titled(recap_of(facts), facts, race)
    return story.model_copy(
        update={
            "games": games,
            "recap": RecapOut.model_validate(dataclasses.asdict(recap)),
            "title_winner": None
            if champion is None
            else StoryChopTeamOut.model_validate(dataclasses.asdict(champion)),
        }
    )


BRACKET_WAIT = 4.0
"""Seconds the recap waits for the league's bracket before it comes without it."""


def _best_ball(card: Card) -> bool:
    return card.regret is not None and card.regret.best_ball


async def _sleeper_rounds(
    odds: OddsService, league_id: str, card: Card, facts: WeekFacts
) -> Sequence[BracketRound]:
    """The bracket Playoff odds reads; none when it isn't needed, is slow or fails."""
    if not facts.playoff or facts.guillotine or _best_ball(card):
        return ()
    try:
        report, _ = await asyncio.wait_for(odds.report(league_id, None), BRACKET_WAIT)
    except (
        OddsNotReadyError,
        NotFoundError,
        UnexpectedPayloadError,
        PlatformUnavailableError,
        TimeoutError,
        ValueError,
    ):
        return ()
    return () if report.bracket is None else report.bracket.rounds


def _story(
    card: Card,
    week: int | None,
    history: list[Game],
    read_at: datetime | None,
    mine: int | None,
) -> tuple[WeekStory, WeekFacts]:
    facts = choose(card, week)
    assert card.story is not None  # choose() raised otherwise  # noqa: S101
    told = with_history(facts, history)
    return WeekStory.of(told, card.story, read_at, mine), told


StyleQuery = Annotated[Style | None, Query(description="Ask for Claude's version in this style")]


def _written(
    request: Request,
    story: WeekStory,
    facts: WeekFacts,
    platform: Literal["sleeper", "espn"],
    league_id: str,
    style: Style | None,
) -> WeekStory:
    """The story with Claude's version beside it. Asking for a style starts its writing
    when nobody has: only from our own pages or with a key, so a link on another site
    can't spend in a signed-in person's name."""
    writer: StoryWriter | None = getattr(request.app.state, "story_writer", None)
    if writer is None or not writer.on or not feature_on(request, RECAP_AI):
        return story
    # A two-week matchup is won over both weeks, which the facts sheet doesn't carry:
    # such a week keeps the built-in recap.
    if any(game.half is not None for game in facts.games):
        return story
    if style is None:
        out = WrittenOut(state="none", style=None)
    else:
        ask = Ask(platform, league_id, facts, style, _caller_key(request))
        ours = bearer(request) is not None or same_origin(request)
        found = writer.write(ask) if ours else writer.read(ask)
        out = WrittenOut(
            state=found.state,
            style=style,
            headline=found.headline,
            games=[WrittenGameOut(game=i, headline=h, text=t) for i, h, t in found.games],
            watch=found.watch,
            chat=found.chat,
        )
    return story.model_copy(update={"written": out})


def _espn_bracket(
    request: Request, caller: str, league_id: str, story: WeekStory
) -> BracketReport | None:
    """The bracket kept from the schedule the extension sent, of the story's own season."""
    kept = playoff_odds.get_odds_store(request).get(caller, league_id)
    return None if kept is None or kept.season != story.season else kept.report.bracket


async def _with_last_week(
    request: Request,
    story: WeekStory,
    card: Card,
    mine: int | None,
    read_at: datetime | None,
) -> WeekStory:
    """``mine``: the asking person's team. ``read_at``: when an ESPN history was read;
    ``None`` for a league just read."""
    book = card.story
    if book is None or mine is None or story.week >= LAST_NFL_WEEK:
        return story
    if story.week != max(book.weeks):
        return story  # an older week: nothing to look up
    lines = waivers.game_lines_of(request.app)
    found = last_week_of(
        book,
        story.week,
        mine,
        long_matchups=card.long_matchups,
        played=None if read_at is None else await lines.week(story.season, story.week),
        coming=await lines.week(story.season, story.week + 1),
        read_at=read_at,
    )
    return story.model_copy(update=_said(found))


def _said(found: LastWeek | GotThrough | None) -> dict[str, object]:
    """The answer's field for what there is to say."""
    if isinstance(found, GotThrough):
        return {"got_through": StoryGotThroughOut.model_validate(dataclasses.asdict(found))}
    if found is None:
        return {}
    return {"last_week": StoryLastWeekOut.model_validate(dataclasses.asdict(found))}


async def _sleeper_team(odds: OddsService, card: Card, user: str | None) -> int | None:
    """The roster of ``user``. The name is looked up once and kept, as for playoff odds; a
    failed lookup only leaves it out."""
    if not user:
        return None
    try:
        owner = await odds.user_id(user)
    except (UnexpectedPayloadError, PlatformUnavailableError):
        return None
    return None if owner is None else card.owners.get(owner)


@router.get(
    "/sleeper/leagues/{league_id}/story",
    response_model=WeekStory,
    dependencies=[Depends(league_place)],
)
@counts_as(Feature.WEEK_RECAP)
async def sleeper_story(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    service: Annotated[TransactionService, Depends(transactions.get_service)],
    rivals: Annotated[RivalryService, Depends(rivalries.get_service)],
    odds: Annotated[OddsService, Depends(playoff_odds.get_service)],
    week: Annotated[int | None, Query(ge=1, le=22)] = None,
    user: Annotated[
        str | None,
        Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username, to find your team"),
    ] = None,
    style: StyleQuery = None,
) -> WeekStory:
    with sleeper_words():
        card = await service.report(league_id)
        facts = choose(card, week)  # a week not finished is told before any history is read
        history: list[Game] = []
        if facts.games or facts.next_games:
            try:
                history = list((await rivals.report(league_id)).games)
            except (
                RivalriesNotReadyError,
                NotFoundError,
                UnexpectedPayloadError,
                PlatformUnavailableError,
            ):
                history = []  # no head-to-head lines: the rest is still true
        mine = await _sleeper_team(odds, card, user)
        story, facts = _story(card, week, history, datetime.now(UTC), mine)
        story = _raced(story, facts, await _sleeper_rounds(odds, league_id, card, facts))
        story = await _with_last_week(request, story, card, mine, None)
        return _written(request, story, facts, "sleeper", league_id, style)


@router.get(
    "/sleeper/leagues/{league_id}/last-week",
    response_model=LastWeekAnswer,
    dependencies=[Depends(league_place)],
)
@not_counted(ON_THE_WAY)
async def sleeper_last_week(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,25}$")],
    user: Annotated[str, Query(pattern=r"^[A-Za-z0-9_]{1,40}$", description="Sleeper username")],
    service: Annotated[WaiverService, Depends(waivers.get_waivers)],
) -> LastWeekAnswer:
    """How ``user``'s newest finished week ended: the story's ``lastWeek`` and
    ``gotThrough``, read from that week alone. An ESPN league's story costs no call, so it
    has no route of its own."""
    with sleeper_words():
        try:
            found = await last_result(service.client, league_id, user)
        except NotFoundError:
            return LastWeekAnswer()
    if found is None:
        return LastWeekAnswer()
    coming = await waivers.game_lines_of(request.app).week(found.season, found.week + 1)
    until = next_kickoff(coming)
    chopped = found.chopped
    said = (
        told(found.scores, coming)
        if chopped is None
        else None
        if until is None
        else got_through(chopped.out, chopped.decided, chopped.mine, chopped.team, until)
    )
    return LastWeekAnswer(week=found.week).model_copy(update=_said(said))


def espn_card(request: Request, league_id: str, store: CardStore) -> tuple[KeptCard, int | None]:
    """The report card kept for an ESPN league, and the asking person's team."""
    caller = _caller_key(request)
    kept = store.get(caller, league_id)
    # Before week 1 is played there is no history to read: the page says when it starts.
    if not history_is_current(request, league_id, None if kept is None else kept.season):
        kept = None
    if kept is None:
        raise HTTPException(
            status_code=404,
            detail="We haven't read this league yet: open it on ESPN with the extension on.",
        )
    return kept, own_team(request.app, caller, league_id)


@router.get(
    "/espn/leagues/{league_id}/story",
    response_model=WeekStory,
    dependencies=[restored(Kind.HISTORY, Kind.RIVALRIES, Kind.WAIVERS)],
)
@counts_as(Feature.WEEK_RECAP)
async def espn_story(
    request: Request,
    league_id: Annotated[str, Path(pattern=r"^\d{1,12}$")],
    store: Annotated[CardStore, Depends(transactions.get_card_store)],
    week: Annotated[int | None, Query(ge=1, le=22)] = None,
    style: StyleQuery = None,
) -> WeekStory:
    caller = _caller_key(request)
    kept, mine = espn_card(request, league_id, store)
    seen = rivalries.get_rivalry_store_of(request.app).get(caller, league_id)
    history = list(seen.value.games) if seen is not None else []
    story, facts = await asyncio.to_thread(_story, kept.card, week, history, kept.read_at, mine)
    bracket = None if _best_ball(kept.card) else _espn_bracket(request, caller, league_id, story)
    story = _raced(story, facts, () if bracket is None else bracket.rounds)
    story = await _with_last_week(request, story, kept.card, mine, kept.read_at)
    return _written(request, story, facts, "espn", league_id, style)
