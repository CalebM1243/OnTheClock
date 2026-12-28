"""ESPN's draft board, practice copy, bracket and scouting: edges that nothing else looked
at (issue #2385), a class per module."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from ontheclock.adapters.espn.frames import encode_init
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.domain.enums import RosterSlot
from ontheclock.playoffodds.espn_bracket import field_from_espn
from ontheclock.practice.espn import (
    KEEP_SECONDS,
    MAX_CALLERS,
    EspnPracticeLeagues,
    EspnPracticeSnapshot,
    espn_facts,
)
from ontheclock.scouting.report import build_report
from tests.espn_helpers import espn_league
from tests.unit.test_espn_board import (
    LEAGUE,
    feed,
    play,
    removed,
    selecting,
    tracker,
)
from tests.unit.test_practice_espn import snapshot
from tests.unit.test_scouting import MATES, SEATS, _mate, corpus_draft


def room_list(players: dict[int, int], owners: dict[int, int]) -> str:
    """The room's INIT with only the picks made: pick number -> player."""
    records = [(owners[n], players[n]) for n in sorted(players)]
    return f"INIT {encode_init(records, league_id=LEAGUE)}"


class TestDraftBoard:
    def test_the_room_going_back_just_our_latest_pick_is_followed(self) -> None:
        board = tracker()
        play(board, 6)
        owners = {n: int(board.context.owner_of_pick(n)) for n in range(1, 8)}
        feed(board, room_list({n: 1000 + n for n in range(1, 6)}, owners))
        assert 6 in board.picks  # the list alone removes nothing
        assert removed(feed(board, selecting(board, 6))) == [6]
        assert sorted(board.picks) == [1, 2, 3, 4, 5]

    def test_a_pick_the_room_no_longer_has_is_not_put_back(self) -> None:
        board = tracker()
        play(board, 5)
        owners = {n: int(board.context.owner_of_pick(n)) for n in range(1, 8)}
        # Pick 3 changed, and pick 5 now names a player already gone at pick 1.
        now = {1: 1001, 2: 1002, 3: 1099, 4: 1004, 5: 1001}
        feed(board, room_list(now, owners))
        assert sorted(board.picks) == [1, 2, 3, 4]
        assert board.picks[3].player.platform_id == "1099"

    def test_our_picks_past_the_end_of_a_changed_list_stay(self) -> None:
        board = tracker()
        play(board, 5)
        owners = {n: int(board.context.owner_of_pick(n)) for n in range(1, 8)}
        feed(board, room_list({1: 1001, 2: 1099, 3: 1003}, owners))
        assert {n: p.player.platform_id for n, p in board.picks.items()} == {
            1: "1001",
            2: "1099",
            3: "1003",
            4: "1004",
            5: "1005",
        }

    def test_the_last_sale_of_a_round_belongs_to_that_round(self) -> None:
        board = tracker(draft_type="AUCTION")
        teams = board.context.settings.teams
        feed(board, "STATE 1")
        for n in range(1, teams + 2):
            feed(board, f"SOLD {1 + n % teams} {1000 + n} 0 1")
        last, next_one = board.picks[teams], board.picks[teams + 1]
        assert (last.round, last.round_pick) == (1, teams)
        assert (next_one.round, next_one.round_pick) == (2, 1)


class TestPracticeLeagues:
    def test_a_copy_that_arrives_old_is_forgotten_that_much_sooner(self) -> None:
        now = [10_000.0]
        store = EspnPracticeLeagues(lambda: now[0])
        store.put("a", "1", snapshot(), age=100.0)
        now[0] += KEEP_SECONDS - 101
        assert store.get("a", "1") is not None
        now[0] += 1
        assert store.get("a", "1") is None

    def test_the_oldest_caller_goes_only_once_there_are_too_many(self) -> None:
        store = EspnPracticeLeagues(lambda: 0.0)
        one = snapshot()
        for n in range(MAX_CALLERS):
            store.put(f"caller {n}", "1", one)
        assert store.count("caller 0") == 1
        store.put("one more", "1", one)
        assert (store.count("caller 0"), store.count("caller 1")) == (0, 1)

    def test_the_lineup_told_to_prep_leaves_out_what_a_cheat_sheet_has_no_place_for(
        self,
    ) -> None:
        raw = espn_league()
        counts = raw["settings"]["rosterSettings"]["lineupSlotCounts"]
        counts["10"] = 1  # a linebacker
        sent = EspnPracticeSnapshot.model_validate({"season": 2026, "teamId": 3, "league": raw})
        slots = espn_facts(EspnPracticeLeagues(lambda: 0.0).put("a", "1", sent)).slots
        assert slots is not None
        assert RosterSlot.QB in slots
        assert RosterSlot.LB not in slots


class TestBracket:
    def parsed(self, playoff_teams: int, *games: tuple[int, int, int, str]) -> object:
        listed = [SimpleNamespace(week=w, home=h, away=a, winner=won) for w, h, a, won in games]
        return field_from_espn(
            listed,  # type: ignore[arg-type]
            seeded=[4, 3, 2, 1],
            playoff_teams=playoff_teams,
            regular_weeks=3,
            reseed=False,
        )

    def test_two_playoff_teams_are_a_bracket(self) -> None:
        now = self.parsed(2, (4, 4, 3, "UNDECIDED")).field  # type: ignore[attr-defined]
        assert (now.rounds, now.round_index, now.teams()) == (1, 0, [4, 3])

    def test_one_playoff_team_is_not(self) -> None:
        with pytest.raises(ValueError, match="two teams"):
            self.parsed(1, (4, 4, 3, "UNDECIDED"))

    def test_the_final_is_the_second_round(self) -> None:
        now = self.parsed(4, (4, 4, 1, "HOME"), (4, 3, 2, "HOME")).field  # type: ignore[attr-defined]
        assert (now.round_index, now.teams()) == (1, [4, 3])


class TestScouting:
    @pytest.mark.parametrize("first_week", ["2026-W34", None])
    def test_of_two_drafts_in_a_season_the_later_one_counts(self, first_week: str | None) -> None:
        newcomer = {**SEATS, 1: "zed"}
        early = corpus_draft("2026", newcomer).model_copy(update={"start_week": first_week})
        late = corpus_draft("2026", SEATS).model_copy(update={"start_week": "2026-W36"})
        report = build_report("sleeper", MATES, [early, late], None)
        ann = _mate(report.leaguemates, "r1")
        assert ann.seasons == 1


class TestMapping:
    @pytest.mark.parametrize(("size", "said"), [(10, False), (12, True)])
    def test_only_a_league_not_yet_full_is_noted(
        self, size: int, said: bool, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw = espn_league()
        raw["settings"]["size"] = size
        with caplog.at_level(logging.INFO, "ontheclock.adapters.espn.mapping"):
            build_context(
                EspnLeague.model_validate(raw), draft_id="d", league_id="1", season="2027"
            )
        assert any("teams listed" in r.getMessage() for r in caplog.records) is said
