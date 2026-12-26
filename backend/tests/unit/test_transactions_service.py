"""The Sleeper report card service on a fake client: what it reads, keeps and refuses."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from ontheclock.adapters.errors import NotFoundError, UnexpectedPayloadError
from ontheclock.adapters.espn.players import SleeperPlayer
from ontheclock.api.transactions import TransactionCard
from ontheclock.domain.enums import Position
from ontheclock.transactions.report import Card
from ontheclock.transactions.service import TransactionService, TransactionsNotReadyError

LEAGUE = "1180000000000000777"
DRAFT = "9900000000000001"
POINTS = {"star": 20.0, "bad1": 6.0, "bad2": 5.0, "bad3": 5.0, "other": 8.0}


class _Player:
    def __init__(self, pid: str) -> None:
        self.first_name, self.last_name, self.position = "P", pid, "RB"
        self.fantasy_positions: tuple[str, ...] = ("RB",)
        self.team = "KC"


class _Row:
    def __init__(self, pid: str) -> None:
        self.player_id, self.player = pid, _Player(pid)


def _matchup(roster_id: int, players: list[str]) -> dict[str, Any]:
    by = sorted(players, key=lambda p: -POINTS[p])
    return {"roster_id": roster_id, "matchup_id": 1, "points": sum(POINTS[p] for p in by[:2]),
            "starters": by[:2], "players": players,
            "players_points": {p: POINTS[p] for p in players}}  # fmt: skip


def _league(**settings: Any) -> dict[str, Any]:
    """A two-team league, three weeks played (as in test_api_transactions)."""
    before = (["bad1", "bad2", "bad3", "other"], ["star"])
    after = (["star", "other"], ["bad1", "bad2", "bad3"])
    answers: dict[str, Any] = {
        f"/league/{LEAGUE}": {
            "league_id": LEAGUE, "season": "2026", "total_rosters": 2,
            "roster_positions": ["RB", "RB", "BN"], "scoring_settings": {},
            "settings": {"type": 0, "playoff_week_start": 15, "playoff_teams": 1} | settings,
        },
        f"/league/{LEAGUE}/rosters": [
            {"roster_id": 1, "owner_id": "1", "players": after[0], "settings": {}},
            {"roster_id": 2, "owner_id": "2", "players": after[1], "settings": {}},
        ],
    }  # fmt: skip
    for week in (1, 2, 3):
        a, b = before if week == 1 else after
        answers[f"/league/{LEAGUE}/matchups/{week}"] = [_matchup(1, a), _matchup(2, b)]
        answers[f"/league/{LEAGUE}/transactions/{week}"] = []
    return answers


class _Client:
    def __init__(self, answers: dict[str, Any], state: dict[str, Any] | None = None) -> None:
        self.answers = answers
        self.state = state or {"season": "2026", "season_type": "regular", "week": 4}
        self.paths: list[str] = []

    async def get_raw(self, path: str) -> Any:
        self.paths.append(path)
        answer = self.answers.get(path)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def get_raw_nfl_state(self) -> Any:
        return self.state

    async def get_season_projections(self, season: str) -> list[_Row]:
        return [_Row(p) for p in POINTS]


def _service(client: _Client, clock: list[float] | None = None) -> TransactionService:
    now = clock if clock is not None else [0.0]
    return TransactionService(client, monotonic=lambda: now[0])  # type: ignore[arg-type]


def _with_draft(answers: dict[str, Any], kind: str) -> dict[str, Any]:
    picks = [
        {"pick_no": n, "round": 1, "roster_id": team, "player_id": p, "metadata": {"amount": a}}
        for n, team, p, a in ((1, 2, "bad1", "3"), (2, 1, "star", "60"))
    ]
    return answers | {
        f"/league/{LEAGUE}/drafts": [{"draft_id": DRAFT, "status": "complete"}],
        f"/draft/{DRAFT}": {"draft_id": DRAFT, "status": "complete", "type": kind,
                            "settings": {"rounds": 1}},
        f"/draft/{DRAFT}/picks": picks,
    }  # fmt: skip


# ------------------------------------------------------------------- reading


def test_a_whole_league_is_graded_with_its_draft() -> None:
    client = _Client(_with_draft(_league(), "snake"))
    service = _service(client)
    card = asyncio.run(service.report(LEAGUE))
    assert card.weeks_graded == 3
    assert card.moves == ()
    draft = asyncio.run(service.draft(LEAGUE))
    assert draft is not None
    assert draft.kind == "snake"
    assert [p.slot for p in draft.picks] == [1, 2]


def test_only_a_dynasty_league_s_draft_grades_name_their_season() -> None:
    for kind, season in ((2, "2026"), (0, None), (1, None)):
        service = _service(_Client(_with_draft(_league(type=kind), "snake")))
        draft = asyncio.run(service.draft(LEAGUE))
        assert draft is not None
        assert draft.only_season == season


def test_an_auction_draft_ranks_by_price() -> None:
    service = _service(_Client(_with_draft(_league(), "auction")))
    draft = asyncio.run(service.draft(LEAGUE))
    assert draft is not None
    assert draft.kind == "auction"
    assert {p.player: p.slot for p in draft.picks} == {"star": 1, "bad1": 2}


@pytest.mark.parametrize(
    ("drafts", "read"),
    [
        (None, False),
        ({"draft_id": DRAFT, "status": "complete"}, False),  # not a list
        ([{"draft_id": DRAFT, "status": "drafting"}], False),
        ([{"status": "complete"}], False),  # no id
        (["complete"], False),
        ([{"draft_id": "../../user/1", "status": "complete"}], False),  # never a path
        ([{"draft_id": "1" * 26, "status": "complete"}], False),
        ([{"draft_id": DRAFT, "status": "complete"}], True),
        ([{"draft_id": "1" * 25, "status": "drafting"}, {"draft_id": DRAFT, "status": "complete"},
          {"draft_id": "123", "status": "complete"}], True),  # the first finished one
        (NotFoundError("gone"), False),
    ],
)  # fmt: skip
def test_only_a_finished_draft_with_a_numeric_id_is_read(drafts: Any, read: bool) -> None:
    answers = _with_draft(_league(), "snake") | {f"/league/{LEAGUE}/drafts": drafts}
    client = _Client(answers)
    service = _service(client)
    draft = asyncio.run(service.draft(LEAGUE))
    assert (draft is not None) is read
    asked = [p for p in client.paths if p.startswith("/draft/")]
    assert asked == ([f"/draft/{DRAFT}", f"/draft/{DRAFT}/picks"] if read else [])


def test_a_league_without_a_season_is_refused_before_anything_else() -> None:
    answers = _league()
    answers[f"/league/{LEAGUE}"] = answers[f"/league/{LEAGUE}"] | {"season": "26"}
    client = _Client(answers)
    with pytest.raises(UnexpectedPayloadError, match="not a season"):
        asyncio.run(_service(client).report(LEAGUE))
    assert client.paths == [f"/league/{LEAGUE}"]


def test_rosters_that_are_not_a_list_are_refused() -> None:
    answers = _league() | {f"/league/{LEAGUE}/rosters": {"1": []}}
    with pytest.raises(UnexpectedPayloadError, match="rosters are not a list"):
        asyncio.run(_service(_Client(answers)).report(LEAGUE))


def _weeks_read(client: _Client) -> list[int]:
    return [int(p.rsplit("/", 1)[1]) for p in client.paths if "/matchups/" in p]


def _weeks_graded(client: _Client) -> list[int]:
    """The weeks whose moves are read too; the week after them is read for its pairings."""
    return [int(p.rsplit("/", 1)[1]) for p in client.paths if "/transactions/" in p]


@pytest.mark.parametrize(
    ("state", "weeks"),
    [
        ({"season": "2026", "season_type": "regular", "week": 3}, 2),  # weeks over
        ({"season": "2026", "season_type": "post", "week": 2}, 18),  # playoffs: all of it
        ({"season": "2027", "season_type": "regular", "week": 2}, 18),  # a later state
        ({"season": "2026", "season_type": "regular", "week": "2"}, 18),  # not a number
    ],
)
def test_the_weeks_read_follow_the_nfl_calendar(state: dict[str, Any], weeks: int) -> None:
    answers = _league()
    for week in range(4, 20):  # not played yet
        answers[f"/league/{LEAGUE}/matchups/{week}"] = []
        answers[f"/league/{LEAGUE}/transactions/{week}"] = []
    client = _Client(answers, state)
    asyncio.run(_service(client).report(LEAGUE))
    assert _weeks_graded(client) == list(range(1, weeks + 1))
    assert _weeks_read(client) == list(range(1, min(weeks + 1, 18) + 1))


@pytest.mark.parametrize(
    "state",
    [
        {"season": "2026", "season_type": "pre", "week": 1},
        {"season": "2026", "season_type": "regular", "week": 1},  # before or during its games
        {"season": "2025", "season_type": "regular", "week": 9},  # state older than the league
    ],
)
def test_a_league_without_a_finished_week_reads_no_week(state: dict[str, Any]) -> None:
    client = _Client(_league(), state)
    with pytest.raises(TransactionsNotReadyError, match="no week has been played"):
        asyncio.run(_service(client).report(LEAGUE))
    assert _weeks_read(client) == []
    assert not [p for p in client.paths if "/transactions/" in p]


def test_the_draft_report_is_not_ready_either_before_a_week_is_over() -> None:
    client = _Client(_league(), {"season": "2026", "season_type": "pre", "week": 1})
    with pytest.raises(TransactionsNotReadyError):
        asyncio.run(_service(client).draft(LEAGUE))
    assert _weeks_read(client) == []


def test_week_two_without_a_scored_week_reads_only_week_one() -> None:
    client = _Client(_league(), {"season": "2026", "season_type": "regular", "week": 2})
    asyncio.run(_service(client).report(LEAGUE))
    assert _weeks_graded(client) == [1]
    assert _weeks_read(client) == [1, 2]


def test_week_ten_with_nine_scored_weeks_reads_nine() -> None:
    answers = _league(last_scored_leg=9)
    for week in range(4, 10):
        answers[f"/league/{LEAGUE}/matchups/{week}"] = []
        answers[f"/league/{LEAGUE}/transactions/{week}"] = []
    client = _Client(answers, {"season": "2026", "season_type": "regular", "week": 10})
    asyncio.run(_service(client).report(LEAGUE))
    assert _weeks_graded(client) == list(range(1, 10))
    assert _weeks_read(client) == list(range(1, 11))


def test_a_league_that_cannot_be_read_is_not_ready() -> None:
    answers = _league()
    answers[f"/league/{LEAGUE}"] = {"season": "2026", "settings": {"type": 0}}  # no id
    with pytest.raises(TransactionsNotReadyError):
        asyncio.run(_service(_Client(answers)).report(LEAGUE))


def test_a_league_with_an_unknown_lineup_slot_is_not_ready() -> None:
    answers = _league()
    answers[f"/league/{LEAGUE}"] = answers[f"/league/{LEAGUE}"] | {"roster_positions": ["XYZ"]}
    with pytest.raises(TransactionsNotReadyError, match="XYZ"):
        asyncio.run(_service(_Client(answers)).report(LEAGUE))


# ------------------------------------------------------------------- keeping


def _counting(service: TransactionService) -> list[str]:
    reads: list[str] = []

    async def read(league_id: str) -> Card:
        reads.append(league_id)
        return Card((), (), 1)

    service._read = read  # type: ignore[method-assign]
    return reads


def test_a_card_is_kept_for_ten_minutes_and_not_a_moment_longer() -> None:
    clock = [0.0]
    service = _service(_Client({}), clock)
    reads = _counting(service)

    async def run() -> None:
        await service.report("1")
        clock[0] = 599.9
        await service.report("1")
        assert reads == ["1"]
        clock[0] = 600.0
        await service.report("1")
        assert reads == ["1", "1"]

    asyncio.run(run())


def test_fifty_cards_are_kept_and_the_oldest_goes_first() -> None:
    service = _service(_Client({}))
    reads = _counting(service)

    async def run() -> None:
        for i in range(50):
            await service.report(str(i))
        assert len(service._kept) == 50
        await service.report("0")  # still kept
        assert len(reads) == 50
        await service.report("50")
        assert len(service._kept) == 50
        await service.report("0")  # pushed out by the 51st
        assert len(reads) == 52

    asyncio.run(run())


def test_fifty_drafts_are_kept() -> None:
    service = _service(_Client(_league()))
    service._drafts = {str(i): None for i in range(50)}
    asyncio.run(service.report(LEAGUE))
    assert len(service._drafts) == 50
    assert "0" not in service._drafts
    assert LEAGUE in service._drafts


def test_one_who_leaves_does_not_stop_the_read_for_the_others() -> None:
    service = _service(_Client({}))
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(league_id: str) -> Card:
        started.set()
        await release.wait()
        return Card((), (), 1)

    service._read = slow  # type: ignore[method-assign]

    async def run() -> None:
        first = asyncio.create_task(service.report("1"))
        await started.wait()
        second = asyncio.create_task(service.report("1"))
        await asyncio.sleep(0)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        release.set()
        card = await asyncio.wait_for(second, 5)
        assert await service.report("1") is card  # and it is kept

    asyncio.run(run())


def test_the_card_uses_the_score_the_commissioner_set() -> None:
    answers = _league()
    first, second = answers[f"/league/{LEAGUE}/matchups/2"]
    answers[f"/league/{LEAGUE}/matchups/2"] = [first | {"custom_points": 0.0}, second]
    card = asyncio.run(_service(_Client(answers)).report(LEAGUE))
    assert card.luck is not None
    one = next(t for t in card.luck.teams if t.team == 1)
    assert one.points_for == sum(
        answers[f"/league/{LEAGUE}/matchups/{w}"][0]["points"] for w in (1, 3)
    )


def _traded(adds: dict[str, int], drops: dict[str, int], **more: Any) -> dict[str, Any]:
    return {"type": "trade", "status": "complete", "adds": adds, "drops": drops, "leg": 2,
            "status_updated": 1, "transaction_id": "1"} | more  # fmt: skip


def _pick(round_: int) -> dict[str, Any]:
    return {"season": "2027", "round": round_, "roster_id": 2, "owner_id": 1}


def test_picks_and_waiver_money_are_on_the_move_and_ungraded_trades_are_counted() -> None:
    money = [{"sender": 1, "receiver": 2, "amount": 5}]
    picks = [_pick(1), _pick(2)]
    three = _traded({"a": 1, "b": 2, "c": 3}, {"a": 2, "b": 3, "c": 1})
    answers = _league()
    answers[f"/league/{LEAGUE}/transactions/2"] = [
        _traded({"star": 1}, {"star": 2}, draft_picks=picks, waiver_budget=money),
        _traded({}, {}, draft_picks=picks, roster_ids=[1, 2]),
        three,
        _traded({}, {}, draft_picks=picks) | {"status": "failed"},
        three | {"status": "failed"},
    ]
    card = asyncio.run(_service(_Client(answers)).report(LEAGUE))
    assert [(m.picks, m.money) for m in card.moves] == [(2, True)]
    whatif = TransactionCard.of(card).whatif
    assert whatif is not None
    assert [(t.picks, t.money) for t in whatif.trades] == [(2, True)]
    assert card.ungraded_trades == 2


def test_a_plain_trade_has_no_extras() -> None:
    answers = _league()
    answers[f"/league/{LEAGUE}/transactions/2"] = [_traded({"star": 1}, {"star": 2})]
    card = asyncio.run(_service(_Client(answers)).report(LEAGUE))
    assert [(m.picks, m.money) for m in card.moves] == [(0, False)]
    whatif = TransactionCard.of(card).whatif
    assert whatif is not None
    assert [(t.picks, t.money) for t in whatif.trades] == [(0, False)]
    assert card.ungraded_trades == 0


def test_a_cornerback_who_also_plays_receiver_counts_as_a_receiver() -> None:
    """Issue #1596: Sleeper lists him as a DB with DB and WR as his fantasy positions."""

    class TwoWay(_Client):
        async def get_season_projections(self, season: str) -> list[_Row]:
            rows = [_Row(p) for p in POINTS]
            for row in rows:
                if row.player_id == "star":
                    row.player.position, row.player.fantasy_positions = "DB", ("DB", "WR")
            return rows

    answers = _with_draft(_league(), "snake")
    answers[f"/league/{LEAGUE}"] |= {"roster_positions": ["WR", "RB", "BN"]}
    for week in (2, 3):  # he scores 20 on his team's bench
        for side in answers[f"/league/{LEAGUE}/matchups/{week}"]:
            if side["roster_id"] == 1:
                side["starters"], side["points"] = ["other"], POINTS["other"]
    answers[f"/league/{LEAGUE}/transactions/1"] = [
        {"type": "trade", "status": "complete", "leg": 1, "roster_ids": [1, 2],
         "adds": {"star": 1, "bad1": 2, "bad2": 2, "bad3": 2},
         "drops": {"bad1": 1, "bad2": 1, "bad3": 1, "star": 2}},
    ]  # fmt: skip
    service = _service(TwoWay(answers))
    card = asyncio.run(service.report(LEAGUE))
    draft = asyncio.run(service.draft(LEAGUE))
    assert draft is not None
    star = next(p for p in draft.picks if p.player == "star")
    assert (star.position, star.unrated) == ("WR", False)
    assert star.value > 0
    # Lineup regret: he belonged in the receiver's spot.
    assert card.regret is not None
    mine = next(t for t in card.regret.teams if t.team == 1)
    assert [w.regret for w in mine.weeks if w.week > 1] == [20.0, 20.0]
    # What if: without the trade his team loses his points.
    assert card.whatif is not None
    assert any(effect != 0 for cell in card.whatif.cells for effect in cell.effects)


def test_a_defender_the_player_list_knows_counts_in_the_best_lineup() -> None:
    """Week 1: the linebacker who sat scored 3 more than the one who started."""
    known = {p: SleeperPlayer(p, f"Line {p}", Position.LB, "KC") for p in ("bad2", "other")}

    class Without(_Client):
        async def get_season_projections(self, season: str) -> list[_Row]:
            return [_Row(p) for p in POINTS if p not in known]

    answers = _league()
    answers[f"/league/{LEAGUE}"]["roster_positions"] = ["RB", "IDP_FLEX", "BN"]
    answers[f"/league/{LEAGUE}/matchups/1"][0]["starters"] = ["bad1", "bad2"]
    service = TransactionService(Without(answers), listed=lambda: known)  # type: ignore[arg-type]
    card = asyncio.run(service.report(LEAGUE))
    assert card.regret is not None
    weeks = next(t.weeks for t in card.regret.teams if t.team == 1)
    assert weeks[0].regret == 3.0


def test_a_defender_only_the_player_list_knows_is_not_rated() -> None:
    """The season's projections hold no defender; a player nobody lists still counts."""

    class Without(_Client):
        async def get_season_projections(self, season: str) -> list[_Row]:
            return [_Row(p) for p in POINTS if p not in ("star", "bad1")]

    listed = {"star": SleeperPlayer("star", "Line Backer", Position.LB, "KC")}
    client = Without(_with_draft(_league(), "snake"))
    service = TransactionService(client, listed=lambda: listed)  # type: ignore[arg-type]
    asyncio.run(service.report(LEAGUE))
    draft = asyncio.run(service.draft(LEAGUE))
    assert draft is not None
    assert {p.player: p.unrated for p in draft.picks} == {"bad1": False, "star": True}
