"""The form estimate on a live league (issue #353): the weekly stats reader and cache,
the outlook built from weeks played, and how Sleeper's live news overrides it."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

import httpx
import pytest

from ontheclock.adapters.errors import PlatformUnavailableError
from ontheclock.adapters.sleeper.client import DEFAULT_PROJECTIONS_URL, SleeperClient
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.backtest.scoring import league_scoring
from ontheclock.domain.enums import Position, RosterSlot
from ontheclock.trades.league import TradeLeague, TradeTeam
from ontheclock.trades.points import PlayerPoints
from ontheclock.waivers.form import THIS_WEEK_SHARE, chance_to_play, weights
from ontheclock.waivers.knowledge import Estimate, Knowledge, News
from ontheclock.waivers.live import LiveKnowledge, LivePlayer
from ontheclock.waivers.live_form import (
    CORRECTION_WEEKS,
    LATEST_TTL_SECONDS,
    SEASON_OVER,
    LiveForm,
    WeeklyStatsStore,
    form_stats,
    live_form,
    week_to_read,
)
from ontheclock.waivers.reserve import return_chance
from ontheclock.waivers.stats import SeasonStats
from tests.conftest import FakeSleeperAPI

SCORING = league_scoring(0.0)


def _rows(entries: list[tuple[str, str, str, float]], week: int | None) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(
        [
            {"player_id": pid, "week": week, "stats": {"pts_std": pts},
             "player": {"first_name": "F", "last_name": pid, "position": pos, "team": team}}
            for pid, pos, team, pts in entries
        ]
    )  # fmt: skip


def _player(
    pid: str,
    week_pts: float,
    per_game: float = 0.0,
    injury: str | None = None,
    team: str = "KC",
    plays_next_week: bool | None = None,
) -> LivePlayer:
    return LivePlayer(
        pid, pid, Position.RB, team, injury, week_pts, per_game, plays_next_week=plays_next_week
    )


SEASON = _rows([("rb", "RB", "KC", 170.0), ("wr", "WR", "BUF", 170.0)], None)
"""Both project 10 points a game in standard scoring."""
WEEKS = [
    _rows([("rb", "RB", "KC", 20.0), ("wr", "WR", "BUF", 4.0)], 1),
    _rows([("rb", "RB", "KC", 22.0), ("te", "TE", "BUF", 5.0)], 2),  # wr missed week 2
    _rows([("rb", "RB", "KC", 18.0), ("wr", "WR", "BUF", 3.0)], 3),
]


def _form(
    players: dict[str, LivePlayer], *, week: int = 4, sleeper_weight: float = 0.0, **kw: Any
) -> LiveForm:
    return live_form(
        week=week,
        weekly=WEEKS,
        season=SEASON,
        players=players,
        scoring=SCORING,
        sleeper_weight=sleeper_weight,
        **kw,
    )


def _knowledge(weeks: int = 3) -> Knowledge:
    return Knowledge(
        SeasonStats.build(WEEKS[:weeks], SEASON, SCORING), News.RESULTS, estimate=Estimate.FORM
    )


# ------------------------------------------------------------------ the outlook


def test_points_per_game_are_the_backtests_form_estimate() -> None:
    form = _form({"rb": _player("rb", 0.0), "wr": _player("wr", 0.0)})  # nothing to mix in
    k = _knowledge()
    assert form.per_game("rb", 4) == pytest.approx(k.per_game("rb", 4))
    assert form.per_game("wr", 4) == pytest.approx(k.per_game("wr", 4))
    assert form.per_game("rb", 4) != form.per_game("wr", 4)  # same prior, different games


def test_an_untagged_players_chance_comes_from_his_run_of_games() -> None:
    form = _form({"rb": _player("rb", 9.0), "wr": _player("wr", 9.0)})
    k = _knowledge()
    played_all = chance_to_play(*k.history("rb", 4), 0)
    assert form.expected("rb", 4) == pytest.approx(played_all * k.per_game("rb", 4))
    streak, share = k.history("wr", 4)
    assert streak == 0
    assert share == pytest.approx(2 / 3)
    assert form.expected("wr", 4) == pytest.approx(
        chance_to_play(0, 2 / 3, 0) * k.per_game("wr", 4)
    )


@pytest.mark.parametrize("tag", ["Out", "IR", "PUP", "Sus", "NA", "out", " ir "])
def test_a_live_out_tag_is_a_hard_zero_this_week(tag: str) -> None:
    form = _form({"rb": _player("rb", 9.0, injury=tag)}, sleeper_weight=0.5)
    assert form.expected("rb", 4) == 0.0
    assert form.outlook("rb", 4, 4) == 0.0


def test_doubtful_and_questionable_take_the_tags_chance() -> None:
    k = _knowledge()
    form = _form({"rb": _player("rb", 9.0, injury="Questionable")})
    assert form.expected("rb", 4) == pytest.approx(0.75 * k.per_game("rb", 4))
    form = _form({"rb": _player("rb", 9.0, injury="Doubtful")})
    assert form.expected("rb", 4) == 0.0
    # An unknown tag says nothing: the run of games decides.
    form = _form({"rb": _player("rb", 9.0, injury="DNR")})
    assert form.expected("rb", 4) == pytest.approx(
        chance_to_play(*k.history("rb", 4), 0) * k.per_game("rb", 4)
    )


def test_sleeper_weight_blends_in_sleepers_weekly_projection() -> None:
    players = {"rb": _player("rb", 9.0)}
    pure = _form(players).expected("rb", 4)
    assert _form(players, sleeper_weight=1.0).expected("rb", 4) == pytest.approx(9.0)
    assert _form(players, sleeper_weight=0.25).expected("rb", 4) == pytest.approx(
        0.75 * pure + 0.25 * 9.0
    )
    # Weight 1 this week is exactly what LiveKnowledge says.
    assert _form(players, sleeper_weight=1.0).expected("rb", 4) == LiveKnowledge(
        4, players
    ).expected("rb", 4)
    with pytest.raises(ValueError, match="sleeper_weight"):
        _form(players, sleeper_weight=1.5)


def test_a_team_on_a_bye_this_week_scores_nothing() -> None:
    this_week = _rows([("rb", "RB", "KC", 9.0), ("other", "WR", "DAL", 0.0)], 4)
    players = {"rb": _player("rb", 9.0), "wr": _player("wr", 0.0, team="BUF")}
    form = _form(players, this_week=this_week)
    assert form.playing == frozenset({"KC"})
    assert form.expected("rb", 4) > 0.0
    assert form.expected("wr", 4) == 0.0
    # Without this week's rows nothing is known about byes: every team plays.
    assert _form(players).expected("wr", 4) > 0.0


def test_a_defence_plays_by_its_own_id() -> None:
    this_week = _rows([("KC", "DEF", "", 7.0)], 4)
    assert _form({}, this_week=this_week).playing == frozenset({"KC"})


def test_later_weeks_follow_the_fitted_chance_or_the_measured_return() -> None:
    k = _knowledge()
    healthy = _form({"rb": _player("rb", 9.0)})
    streak, share = k.history("rb", 4)
    assert healthy.outlook("rb", 6, 4) == pytest.approx(
        chance_to_play(streak, share, 2) * (0.64 * k.per_game("rb", 4, later=True) + 0.36 * 9.0)
    )
    hurt = _form({"rb": _player("rb", 0.0, injury="IR")})
    assert streak is not None
    assert hurt.outlook("rb", 6, 4) == pytest.approx(
        return_chance(None, 2, streak) * k.per_game("rb", 4, later=True)
    )
    # Coming back: the further ahead, the likelier he plays.
    assert 0.0 < hurt.outlook("rb", 5, 4) < hurt.outlook("rb", 8, 4)
    assert hurt.outlook("rb", 5, 4) < healthy.outlook("rb", 5, 4)


def test_no_game_next_week_and_unknown_players() -> None:
    form = _form({"rb": _player("rb", 9.0, plays_next_week=False)})
    assert form.outlook("rb", 5, 4) == 0.0
    assert form.outlook("rb", 6, 4) > 0.0
    assert form.expected("nobody", 4) == form.outlook("nobody", 6, 4) == 0.0
    assert form.per_game("nobody", 4) == 0.0


def test_a_player_the_season_knows_nothing_about_uses_sleepers_numbers() -> None:
    form = _form({"new": _player("new", 6.0, per_game=4.0)})
    assert form.per_game("new", 4) == 6.0
    assert form.expected("new", 4) == pytest.approx(chance_to_play(None, 0.0, 0) * 6.0)


def test_only_weeks_before_the_decided_week_are_read() -> None:
    """A backtest may pass a whole season: weeks from ``week`` on must not count."""
    players = {"rb": _player("rb", 0.0)}
    early = live_form(week=2, weekly=WEEKS, season=SEASON, players=players, scoring=SCORING)
    assert early.knowledge.stats.weeks == 1
    assert early.per_game("rb", 2) == pytest.approx(_knowledge(1).per_game("rb", 2))
    first = live_form(week=1, weekly=WEEKS, season=SEASON, players=players, scoring=SCORING)
    assert first.knowledge.stats.weeks == 0
    assert first.per_game("rb", 1) == pytest.approx(10.0 * weights(Position.RB).prior_scale)
    with pytest.raises(ValueError, match="week"):
        live_form(week=0, weekly=WEEKS, season=SEASON, players=players, scoring=SCORING)


def test_a_player_seen_only_in_week_one_uses_his_games() -> None:
    weekly = [_rows([("new", "RB", "KC", 20.0)], 1), *WEEKS[1:]]
    form = live_form(
        week=4, weekly=weekly, season=SEASON, players={"new": _player("new", 0.0)},
        scoring=SCORING,
    )  # fmt: skip
    assert form.per_game("new", 4) == pytest.approx(form.knowledge.per_game("new", 4))
    assert form.per_game("new", 4) != 0.0


def test_expected_is_kept_per_player() -> None:
    form = _form({"rb": _player("rb", 9.0)})
    first = form.expected("rb", 4)
    assert form._cache == {"rb": first}
    assert form.expected("rb", 4) == first


# ------------------------------------------- this week's role in later weeks (#608)


def _at(position: Position, this_week: float, **kw: Any) -> tuple[LiveForm, float]:
    """A form outlook for one player, "p", who scored 4 a game, and his form number."""
    season = _rows([("p", position.value, "KC", 170.0)], None)
    weekly = [_rows([("p", position.value, "KC", 4.0)], w) for w in (1, 2, 3)]
    player = _player("p", this_week, **kw)
    form = live_form(
        week=4, weekly=weekly, season=season, scoring=SCORING, sleeper_weight=1.0,
        players={"p": replace(player, position=position)},
    )  # fmt: skip
    return form, form.knowledge.per_game("p", 4, later=True)


def _later(form: LiveForm) -> float:
    """Points per game as a later week's outlook reads it: its chance divided out."""
    streak, share = form.knowledge.history("p", 4)
    return form.outlook("p", 6, 4) / chance_to_play(streak, share, 2)


@pytest.mark.parametrize("position", list(THIS_WEEK_SHARE))
@pytest.mark.parametrize("gap", [12.0, -3.0])
def test_later_weeks_move_toward_this_weeks_projection(position: Position, gap: float) -> None:
    _, base = _at(position, 0.0)
    form, _ = _at(position, base + gap)
    mixed = base + THIS_WEEK_SHARE[position] * gap
    assert form.per_game("p", 4) == pytest.approx(mixed)
    assert _later(form) == pytest.approx(mixed)
    assert form.expected("p", 4) == form.outlook("p", 4, 4) == base + gap


def test_a_projection_equal_to_form_moves_nothing() -> None:
    _, base = _at(Position.RB, 0.0)
    form, _ = _at(Position.RB, base)
    assert form.per_game("p", 4) == pytest.approx(base)


def test_the_shares_are_frozen() -> None:
    """Fitted once by research #600; a change needs a new measurement."""
    assert dict(THIS_WEEK_SHARE) == {
        Position.QB: 0.48,
        Position.RB: 0.36,
        Position.WR: 0.38,
        Position.TE: 0.41,
    }


@pytest.mark.parametrize(
    ("position", "this_week", "tag"),
    [
        (Position.RB, 0.0, None),  # a bye, no projection, or a game already counted out
        (Position.RB, -0.5, None),
        (Position.RB, 20.0, "Questionable"),
        (Position.RB, 20.0, "Doubtful"),
        (Position.RB, 20.0, "Out"),
        (Position.RB, 20.0, "IR"),
        (Position.RB, 20.0, "DNR"),
        (Position.K, 20.0, None),
        (Position.DEF, 20.0, None),
    ],
)
def test_later_weeks_stay_on_form(position: Position, this_week: float, tag: str | None) -> None:
    form, base = _at(position, this_week, injury=tag)
    assert form.per_game("p", 4) == pytest.approx(base)


def test_a_bye_this_week_does_not_pull_later_weeks_toward_zero() -> None:
    zero, base = _at(Position.RB, 0.0)
    assert _later(zero) == pytest.approx(base)


def test_a_player_taken_as_healthy_is_not_mixed() -> None:
    """:meth:`LiveForm.healthy` is given a made-up projection, not Sleeper's."""
    form, base = _at(Position.RB, 20.0)
    healed = form.healthy(form.players, "p")
    assert healed.per_game("p", 4) == pytest.approx(base)


def test_a_player_the_season_knows_nothing_about_is_not_mixed() -> None:
    form = _form({"new": _player("new", 3.0, per_game=8.0)})
    assert form.per_game("new", 4) == 8.0


def test_a_trade_value_moves_with_this_weeks_projection() -> None:
    def rest(this_week: float) -> float:
        form, _ = _at(Position.RB, this_week)
        league = TradeLeague(
            week=4, regular_weeks=8, playoff_teams=2, playoff_weeks=1, seats=(RosterSlot.RB,),
            roster_cap=3, players=form.players, teams=(TradeTeam("1", "A", ("p",)),),
            free=frozenset(), outlook=form,
        )  # fmt: skip
        return PlayerPoints(league).of("p")

    # This week's own points differ by 20; the four later weeks add the rest.
    assert rest(25.0) - rest(5.0) > 20.0 + 3 * THIS_WEEK_SHARE[Position.RB] * 20.0 * 0.8


# ------------------------------------------------------------- the stats reader


class _Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int, bool]] = []
        self.fail: set[int] = set()

    async def get_week_stats(self, season: str, week: int, *, fresh: bool = False) -> Any:
        self.calls.append((season, week, fresh))
        await asyncio.sleep(0.001)
        if week in self.fail:
            raise PlatformUnavailableError("down")
        return _rows([("rb", "RB", "KC", float(week))], week)


def _store(client: _Client, now: list[float]) -> WeeklyStatsStore:
    return WeeklyStatsStore(client, monotonic=lambda: now[0])  # type: ignore[arg-type]


def test_past_weeks_are_read_once_and_the_latest_again_after_six_hours() -> None:
    client, now = _Client(), [0.0]
    store = _store(client, now)

    async def run() -> None:
        weeks = await store.played("2026", 5)
        assert [w[0].week for w in weeks] == [1, 2, 3, 4]
        assert sorted(client.calls) == [("2026", w, w > 4 - CORRECTION_WEEKS) for w in (1, 2, 3, 4)]
        client.calls.clear()
        now[0] = LATEST_TTL_SECONDS - 1
        await store.played("2026", 5)
        assert client.calls == []
        now[0] = LATEST_TTL_SECONDS
        await store.played("2026", 5)
        assert client.calls == [("2026", 4, True)]  # only the latest, past Sleeper's cache
        client.calls.clear()
        # A new week: week 4 is final now, but the copy held was read before that, so it
        # is read once more, past Sleeper's cache; week 5 is read.
        await store.played("2026", 6)
        assert sorted(client.calls) == [("2026", 4, True), ("2026", 5, True)]
        client.calls.clear()
        now[0] += 10 * LATEST_TTL_SECONDS
        await store.played("2026", 6)
        assert client.calls == [("2026", 5, True)]  # week 4 is kept for good

    asyncio.run(run())


def test_concurrent_askers_share_each_weeks_read() -> None:
    client, now = _Client(), [0.0]
    store = _store(client, now)

    async def run() -> None:
        await asyncio.gather(*(store.played("2026", 4) for _ in range(5)))

    asyncio.run(run())
    assert sorted(client.calls) == [("2026", 1, False), ("2026", 2, False), ("2026", 3, True)]


def test_week_one_reads_nothing_and_bad_weeks_are_refused() -> None:
    client, now = _Client(), [0.0]
    store = _store(client, now)
    assert asyncio.run(store.played("2026", 1)) == []
    assert client.calls == []
    for week in (0, 20):
        with pytest.raises(ValueError, match="week"):
            asyncio.run(store.played("2026", week))


def test_a_failed_read_fails_the_ask_and_is_tried_again_next_time() -> None:
    client, now = _Client(), [0.0]
    store = _store(client, now)
    client.fail = {2}
    with pytest.raises(PlatformUnavailableError):
        asyncio.run(store.played("2026", 4))
    client.fail = set()
    client.calls.clear()
    weeks = asyncio.run(store.played("2026", 4))
    assert len(weeks) == 3
    assert ("2026", 2, False) in client.calls
    assert ("2026", 1, False) not in client.calls  # week 1 was kept


def test_a_new_season_drops_the_old_one() -> None:
    client, now = _Client(), [0.0]
    store = _store(client, now)
    asyncio.run(store.played("2026", 3))
    client.calls.clear()
    asyncio.run(store.played("2027", 2))
    assert client.calls == [("2027", 1, True)]
    client.calls.clear()
    asyncio.run(store.played("2026", 3))
    assert len(client.calls) == 2  # read again: only one season is kept


# ------------------------------------------------------------------ the client


def test_the_client_reads_a_weeks_stats(fake_sleeper: FakeSleeperAPI) -> None:
    seen: list[httpx.URL] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(
            200,
            json=[{"player_id": "4046", "week": 3, "category": "stat", "stats": {"pts_std": 21.5},
                   "player": {"position": "QB", "team": "KC"}}],
        )  # fmt: skip

    fake_sleeper.router.get(url__startswith=f"{DEFAULT_PROJECTIONS_URL}/stats/").mock(
        side_effect=answer
    )

    async def main() -> None:
        async with SleeperClient() as client:
            rows = await client.get_week_stats("2026", 3)
            assert [(r.player_id, r.week, r.stats["pts_std"]) for r in rows] == [("4046", 3, 21.5)]
            await client.get_week_stats("2026", 3, fresh=True)
            for season, week, match in (
                ("26", 3, "season"),
                ("2026", 0, "week"),
                ("2026", 19, "week"),
            ):
                with pytest.raises(ValueError, match=match):
                    await client.get_raw_week_stats(season, week)
            with pytest.raises(ValueError, match="positions"):
                await client.get_raw_week_stats("2026", 3, ("IDP",))

    asyncio.run(main())
    assert [url.path for url in seen] == ["/stats/nfl/2026/3"] * 2
    query = dict(seen[0].params.multi_items())
    assert query["season_type"] == "regular"
    assert "_" not in query  # a final week may come from Sleeper's cache
    assert "_" in dict(seen[1].params.multi_items())
    assert seen[0].params.get_list("position[]") == ["QB", "RB", "WR", "TE", "K", "DEF"]


@pytest.mark.parametrize(
    ("state", "week"),
    [
        ({"season_type": "pre", "week": 1}, None),
        ({"season_type": "regular", "week": 1}, 1),
        ({"season_type": "regular", "week": 18}, 18),
        ({"season_type": "regular", "week": 19}, None),
        ({"season_type": "regular"}, None),
        ({"season_type": "post", "week": 2}, 19),
        ({"season_type": "off", "week": 0, "season_has_scores": True}, 19),
        ({"season_type": "off", "week": 0, "season_has_scores": False}, None),
    ],
)
def test_the_calendar_says_which_week_to_read_before(
    state: dict[str, object], week: int | None
) -> None:
    assert week_to_read(state) == week


def test_every_week_counts_once_the_season_is_over() -> None:
    weeks: list[list[SleeperStatRow]] = [[] for _ in range(18)]
    scoring = league_scoring(1.0)
    assert form_stats(SEASON_OVER, weeks, [], scoring).weeks == 18
    with pytest.raises(ValueError, match="not a regular-season week"):
        form_stats(SEASON_OVER + 1, weeks, [], scoring)
