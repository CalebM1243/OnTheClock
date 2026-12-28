"""What just happened, from two reads of the week's stats (lineups/moments.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from ontheclock.lineups.moments import PER_PLAYER, Moments, Stats, words_of, worth

AT = datetime(2026, 12, 27, 18, tzinfo=UTC)
PPR = {"rec": 1.0, "rec_yd": 0.1, "rec_td": 6.0, "pass_yd": 0.04, "pass_td": 4.0}


def ppr(stats: Stats) -> float:
    return sum(PPR.get(k, 0.0) * v for k, v in stats.items())


def reads(*rows: dict[str, Stats], every: timedelta = timedelta(seconds=30)) -> Moments:
    moments = Moments()
    for i, row in enumerate(rows):
        moments.observe(2026, 16, row, AT + every * i)
    return moments


def said(moments: Moments, player: str = "p") -> list[str]:
    return [m.words for m in moments.of(2026, 16, [player])]


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"rec": 1, "rec_yd": 34, "rec_td": 1}, "34-yard touchdown catch"),
        ({"rec": 1, "rec_yd": 9}, "9-yard catch"),
        ({"rec": 2, "rec_yd": 31}, "2 catches, 31 yards"),
        ({"rec": 2, "rec_yd": 31, "rec_td": 1}, "2 catches, 31 yards, touchdown"),
        ({"rush_att": 1, "rush_yd": -3}, "-3-yard run"),
        ({"rush_att": 1, "rush_yd": 12, "rush_td": 1}, "12-yard touchdown run"),
        ({"pass_cmp": 1, "pass_yd": 22}, "22-yard pass"),
        ({"pass_int": 1}, "Interception"),
        ({"fgm": 1, "fgm_yds": 48}, "Field goal from 48"),
        ({"xpm": 1}, "Extra point"),
        ({"sack": 2, "int": 1}, "2 sacks; interception"),
        ({"def_td": 1, "pts_allow": 0}, "Defensive touchdown"),
        ({"pts_allow": 7}, "Gave up 7 points"),
        ({"rec_yd": 4}, "4 receiving yards added"),
        ({"fum_lost": 1, "rec": 1, "rec_yd": 8}, "8-yard catch; fumble lost"),
        ({"rec_tgt": 1, "off_snp": 3}, None),
    ],
)
def test_each_kind_of_play_is_said_from_the_difference(
    change: dict[str, float], words: str | None
) -> None:
    assert words_of(change) == words


def test_the_first_read_is_only_a_starting_point() -> None:
    moments = reads({"p": {"rec": 4, "rec_yd": 60, "rec_td": 1}})
    assert said(moments) == []
    assert moments.since(2026, 16) == AT
    assert moments.since(2026, 17) is None


def test_a_throw_and_his_receiver_s_catch_are_two_moments() -> None:
    moments = reads(
        {"qb": {}, "wr": {}},
        {
            "qb": {"pass_cmp": 1, "pass_yd": 34, "pass_td": 1},
            "wr": {"rec": 1, "rec_yd": 34, "rec_td": 1},
        },
    )
    assert said(moments, "qb") == ["34-yard touchdown pass"]
    assert said(moments, "wr") == ["34-yard touchdown catch"]
    (catch,) = moments.of(2026, 16, ["wr"])
    assert worth(catch, ppr) == pytest.approx(1 + 3.4 + 6)


def test_a_player_new_to_the_feed_did_all_of_it_since() -> None:
    assert said(reads({"q": {"rec": 1}}, {"p": {"rec": 1, "rec_yd": 5}})) == ["5-yard catch"]


def test_a_touchdown_taken_back_takes_the_old_line_with_it() -> None:
    moments = reads(
        {"p": {}},
        {"p": {"rec": 1, "rec_yd": 20, "rec_td": 1}},
        {"p": {"rec": 1, "rec_yd": 20}},
    )
    assert said(moments) == ["Taken back: touchdown catch"]
    assert worth(moments.of(2026, 16, ["p"])[0], ppr) == -6.0


def test_nothing_is_made_up_for_a_gap() -> None:
    moments = reads({"p": {}}, {"p": {"rec": 3, "rec_yd": 40}}, every=timedelta(minutes=10))
    assert said(moments) == []
    moments.observe(2026, 16, {"p": {"rec": 4, "rec_yd": 47}}, AT + timedelta(minutes=10.5))
    assert said(moments) == ["7-yard catch"]


def test_a_range_scored_defense_is_worth_what_the_total_now_pays() -> None:
    moments = reads({"KC": {"pts_allow": 6}}, {"KC": {"pts_allow": 13}})
    banded = lambda stats: 7.0 if stats.get("pts_allow", 0) < 7 else 4.0  # noqa: E731
    assert worth(moments.of(2026, 16, ["KC"])[0], banded) == -3.0


def test_memory_stays_bounded_over_a_sunday_and_the_weeks_after() -> None:
    players = [str(i) for i in range(50)]
    rows: list[dict[str, Stats]] = [
        {p: {"rec": n, "rec_yd": 10 * n} for p in players} for n in range(200)
    ]
    moments = reads(*rows)
    assert len(moments.of(2026, 16, players)) == 50 * PER_PLAYER
    for week in (17, 18):
        moments.observe(2026, week, rows[0], AT + timedelta(days=7 * week))
    assert moments.since(2026, 16) is None
    assert moments.since(2026, 17) is not None
