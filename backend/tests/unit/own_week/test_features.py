from dataclasses import replace

import pytest

from ontheclock.waivers.own_week import UnavailableError, forecast, model
from ontheclock.waivers.own_week.data import Injury, Inputs, Season
from tests.own_week_helpers import inputs, scrambled, sleeper


def test_every_rostered_player_of_a_playing_team_gets_a_number() -> None:
    made = forecast(inputs(), 5)
    assert set(made.players) == {sleeper(p) for p in inputs().ranks}
    assert all(p.points >= 0 and 0 <= p.chance <= 1 for p in made.players.values())
    assert made.players[sleeper("r1")].expected > 0


@pytest.mark.parametrize("week", [1, 2, 5])
def test_nothing_of_this_week_or_later_is_read(week: int) -> None:
    before = inputs()
    assert forecast(scrambled(before, week), week) == forecast(before, week)


def _features(data: Inputs, week: int = 5, **more: object) -> dict[str, dict[str, float | None]]:
    seen: list[dict[str, float | None]] = []
    real = model.predict

    def spy(position: str, r: dict[str, float | None]) -> float:
        seen.append(dict(r))
        return real(position, r)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(model, "predict", spy)
        made = forecast(data, week, **more)  # type: ignore[arg-type]
    return dict(zip(made.players, seen, strict=True))


def test_no_injury_report_yet_uses_sleeper_tags() -> None:
    data = replace(inputs(), injuries=[i for i in inputs().injuries if i.week < 5])
    tags = {sleeper("r1"): "Out", sleeper("w1"): "Questionable"}
    made = forecast(data, 5, tags=tags)
    assert made.players[sleeper("r1")].chance == 0
    assert made.players[sleeper("w1")].chance == model.constants()["chance"]["Q limited"]
    assert _features(data, tags=tags)[sleeper("w1")]["dnp"] == 0
    # his share is now up for grabs
    assert _features(data, tags=tags)[sleeper("w2")]["v_csh"] > 0  # type: ignore[operator]


def test_a_sleeper_tag_sits_a_player_the_report_cleared() -> None:
    assert forecast(inputs(), 5, tags={sleeper("r1"): "IR"}).players[sleeper("r1")].chance == 0


def test_the_report_counts_practice() -> None:
    data = replace(inputs(), injuries=[Injury(5, "w1", "Questionable", "Did Not Participate")])
    assert forecast(data, 5).players[sleeper("w1")].chance == model.constants()["chance"]["Q none"]


def test_no_roster_yet_uses_the_latest_one_with_sleeper_teams() -> None:
    data = replace(inputs(), rosters=[r for r in inputs().rosters if r.week < 5])
    moved = _features(data, teams={sleeper("w1"): "BBB"})
    assert moved[sleeper("w1")]["moved"] == 1
    assert moved[sleeper("r1")]["moved"] == 0


def test_no_roster_file_at_all_uses_sleeper_teams() -> None:
    data = replace(inputs(), rosters=[])
    made = forecast(data, 5, teams={sleeper(p): "AAA" for p in ("r1", "w1")})
    assert {sleeper("r1"), sleeper("w1")} <= set(made.players)


def test_no_line_uses_the_teams_own_average_and_no_spread() -> None:
    data = inputs()
    data = replace(
        data,
        games=[replace(g, spread=None, total=None) if g.week == 5 else g for g in data.games],
    )
    f = _features(data)[sleeper("r1")]
    # weeks 1-4: (45..48) / 2 + 1.5
    assert f["imp"] == pytest.approx(24.75)
    assert f["spread"] == 0
    assert _features(data, week=1)[sleeper("r1")]["timp"] is None


def test_weather_is_unknown_before_the_game_and_known_indoors() -> None:
    assert _features(inputs())[sleeper("r1")]["wind"] is None
    assert _features(inputs(), game_weather=True)[sleeper("r1")]["wind"] == 12
    dome = replace(inputs(), games=[replace(g, dome=True) for g in inputs().games])
    assert _features(dome)[sleeper("r1")]["temp"] == 70


def test_missing_snap_weeks_use_the_weeks_held(caplog: pytest.LogCaptureFixture) -> None:
    data = inputs()
    season = data.season
    held = Season(
        season.year, season.lines, season.expected, [s for s in season.snaps if s.week < 4]
    )
    f = _features(replace(data, season=held))[sleeper("r1")]
    assert f["l_snap"] == pytest.approx(0.59)
    assert "snap counts lack weeks [4]" in caplog.text


def test_the_backup_is_expected_when_the_starter_is_out() -> None:
    assert _features(inputs())[sleeper("q1")]["isqb1"] == 1
    data = replace(inputs(), injuries=[Injury(5, "q1", "Out", "")])
    assert _features(data)[sleeper("q2")]["isqb1"] == 1


@pytest.mark.parametrize("part", ["lines", "expected"])
def test_stats_behind_the_last_finished_week(part: str) -> None:
    data = inputs()
    season = data.season
    cut = Season(
        season.year,
        [x for x in season.lines if x.week < 4] if part == "lines" else season.lines,
        {k: v for k, v in season.expected.items() if k[0] < 4}
        if part == "expected"
        else season.expected,
        season.snaps,
    )
    with pytest.raises(UnavailableError, match="behind"):
        forecast(replace(data, season=cut), 5)
    forecast(replace(data, season=cut), 4)


def test_no_preseason_ranks_or_no_games() -> None:
    with pytest.raises(UnavailableError, match="ranks"):
        forecast(replace(inputs(), ranks={}), 5)
    with pytest.raises(UnavailableError, match="no games"):
        forecast(inputs(), 12)
