"""How long players with the same injury were out (issue #2230), on made-up seasons."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from ontheclock.config import Settings
from ontheclock.main import create_app
from ontheclock.time_out import counts
from ontheclock.time_out.cases import Case, season_cases
from ontheclock.time_out.parts import part_of
from tests.conftest import FakeSleeperAPI

WEEKS = range(1, 11)


def test_parts_are_read_from_the_reports_words() -> None:
    assert part_of("Right Hamstring") == "hamstring"
    assert part_of("Quadricep") == "quad"
    assert part_of("rib") == "ribs"
    assert part_of("Knee - ACL") == "knee"
    for words in ("Illness", "Not injury related - resting player", "Rest", "", None):
        assert part_of(words) is None


class Season:
    """Teams AAA and BBB, ten weeks; AAA has week 6 off."""

    def __init__(self) -> None:
        self.rosters: list[dict[str, str]] = []
        self.snaps: list[dict[str, str]] = []
        self.injuries: list[dict[str, str]] = []
        for team in ("AAA", "BBB"):
            self.add(f"line-{team}", team, position="T", out=())

    def add(
        self,
        name: str,
        team: str | Callable[[int], str] = "AAA",
        *,
        position: str = "WR",
        out: tuple[int, ...],
        hurt: dict[int, str] | None = None,
        reserve: tuple[int, ...] = (),
        share: float = 0.8,
    ) -> None:
        for week in WEEKS:
            on = team if isinstance(team, str) else team(week)
            self.rosters.append(
                {
                    "game_type": "REG",
                    "position": position,
                    "gsis_id": name,
                    "pfr_id": f"pfr-{name}",
                    "week": str(week),
                    "team": on,
                    "status": "RES" if week in reserve else "ACT",
                }
            )
            if week not in out and not (on == "AAA" and week == 6):
                self.snaps.append(
                    {
                        "game_type": "REG",
                        "week": str(week),
                        "team": on,
                        "pfr_player_id": f"pfr-{name}",
                        "offense_snaps": "40",
                        "offense_pct": str(share),
                    }
                )
        for week, words in (hurt or {}).items():
            self.injuries.append(
                {
                    "gsis_id": name,
                    "week": str(week),
                    "report_primary_injury": words,
                    "practice_primary_injury": "",
                }
            )

    def cases(self) -> dict[str, list[Case]]:
        found, _ = season_cases(2024, self.rosters, self.snaps, self.injuries, {})
        by_player: dict[str, list[Case]] = {}
        for case in found:
            by_player.setdefault(case.player, []).append(case)
        return by_player


def test_weeks_out_are_counted_from_the_first_game_missed_to_the_return() -> None:
    season = Season()
    season.add("two", out=(3, 4), hurt={3: "Hamstring", 4: "Hamstring"})
    season.add("over a bye", out=(5, 7), hurt={5: "Ankle", 7: "Ankle"})
    season.add("to the end", out=(8, 9, 10), hurt={8: "Knee"}, reserve=(9, 10))
    season.add("healthy scratch", out=(4,))
    season.add("ill", out=(4,), hurt={4: "Illness"})
    season.add("backup", out=(4,), hurt={4: "Toe"}, share=0.1)
    cases = season.cases()
    assert [(c.weeks, c.back, c.reserve) for c in cases["two"]] == [(2, True, False)]
    assert [(c.weeks, c.back) for c in cases["over a bye"]] == [(3, True)]
    assert [(c.part, c.weeks, c.back, c.reserve) for c in cases["to the end"]] == [
        ("knee", 2, False, True)
    ]
    assert set(cases) == {"two", "over a bye", "to the end"}


def test_a_trade_two_parts_at_once_and_being_out_twice() -> None:
    season = Season()
    season.add(
        "traded",
        lambda week: "AAA" if week < 4 else "BBB",
        out=(3, 4),
        hurt={3: "Calf", 4: "Calf"},
    )
    season.add("both", out=(3,), hurt={3: "Hip/Groin"})
    season.add("again", out=(2, 4, 9), hurt={2: "Back", 4: "Back", 9: "Neck"})
    cases = season.cases()
    assert [(c.weeks, c.back) for c in cases["traded"]] == [(2, True)]
    assert [c.part for c in cases["both"]] == ["hip"]
    assert [(c.part, c.weeks, c.again) for c in cases["again"]] == [
        ("back", 1, True),
        ("back", 1, True),
        ("neck", 1, None),
    ]


def _case(weeks: int, *, back: bool = True, season: int = 2024, reserve: bool = False) -> Case:
    return Case(season, "p", "WR", "hamstring", weeks, back, reserve, None)


def test_the_curve_counts_a_cut_short_absence_only_while_it_lasted() -> None:
    cases = [_case(1), _case(1, back=False), _case(3), _case(4)]
    # Week 1: 1 of 4 back. The one cut short then leaves the count: 2 remain at week 3.
    assert counts.curve(cases)[:5] == [0.25, 0.25, 0.625, 1.0, 1.0]


def test_few_cases_give_only_the_count_and_old_reserve_stays_are_left_out() -> None:
    assert counts.summary([_case(1)] * 39) == {"cases": 39}
    assert "back" in counts.summary([_case(1)] * 40)
    old = [_case(5, season=2019, reserve=True)] * 40
    assert counts.groups(old)["on_reserve"] == {"cases": 0}


def test_the_same_cases_give_the_same_file() -> None:
    cases = [_case(w % 4 + 1) for w in range(60)]
    assert counts.text(cases, range(2013, 2026)) == counts.text(cases[:], range(2013, 2026))


def test_the_route_answers_from_the_file_even_when_sleeper_is_down(
    fake_sleeper: FakeSleeperAPI,
) -> None:
    app = create_app(Settings(environment="test"))
    with TestClient(app) as client:
        body = client.get("/api/v1/time-out?part=knee&position=RB").json()
        assert (body["part"], body["position"], body["first"]) == ("knee", "RB", 2013)
        assert body["everyone"]["cases"] >= 40
        assert body["everyone"]["back"] == sorted(body["everyone"]["back"])
        assert body["hurt"] == []
        assert {"part": "hamstring", "label": "Hamstring"} in body["parts"]
        assert client.get("/api/v1/time-out?part=nonsense").json()["part"] == "hamstring"
