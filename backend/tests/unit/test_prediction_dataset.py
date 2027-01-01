from __future__ import annotations

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.adp import AdpTable
from ontheclock.prediction.corpus import CorpusDraft
from ontheclock.prediction.dataset import (
    MAX_ROUNDS,
    AdpBook,
    DatasetConfig,
    format_problem,
    hash_uniform,
    is_adp_draft,
    is_usable,
    left_out_reason,
    spec_for,
    universe_for,
    weeks_between,
)
from ontheclock.prediction.synthetic import (
    LINEUP,
    STYLES,
    generate_drafts,
    make_world,
)
from tests.prediction_helpers import make_draft, small_drafts, small_world

PLAYERS = [(f"p{i}", Position.RB) for i in range(16)]


def _draft(**kwargs: object) -> object:
    defaults: dict[str, object] = {"teams": 8, "rounds": 2}
    return make_draft(PLAYERS, **(defaults | kwargs))  # type: ignore[arg-type]


def test_usable_drafts_are_complete_snake_or_linear_leagues() -> None:
    config = DatasetConfig()
    assert is_usable(_draft(), config)  # type: ignore[arg-type]
    assert is_usable(_draft(draft_type=DraftType.LINEAR), config)  # type: ignore[arg-type]
    assert is_usable(_draft(league_kind=LeagueKind.KEEPER), config)  # type: ignore[arg-type]
    assert not is_usable(_draft(draft_type=DraftType.AUCTION), config)  # type: ignore[arg-type]
    assert not is_usable(_draft(league_kind=LeagueKind.DYNASTY), config)  # type: ignore[arg-type]
    assert not is_usable(_draft(league_kind=LeagueKind.MOCK), config)  # type: ignore[arg-type]
    assert is_usable(_draft(league_kind=LeagueKind.MOCK), DatasetConfig(include_mocks=True))  # type: ignore[arg-type]
    assert not is_usable(make_draft(PLAYERS, teams=4, rounds=4), config)  # too few teams
    assert not is_usable(make_draft(PLAYERS[:15], teams=8, rounds=2), config)  # a pick missing
    with pytest.raises(ValueError, match="adp_share"):
        DatasetConfig(adp_share=1.0)


def test_boards_deeper_than_the_models_were_measured_on_are_left_out() -> None:
    """On the first real corpus, boards of 23 rounds and more drafted differently from
    ordinary ones (and were most of the superflex drafts), so they are not pooled in."""

    def board(rounds: int) -> CorpusDraft:
        players = [(f"p{i}", Position.RB) for i in range(8 * rounds)]
        return make_draft(players, teams=8, rounds=rounds)

    config = DatasetConfig()
    assert (MAX_ROUNDS, config.max_rounds) == (22, 22)
    assert left_out_reason(board(22), config) is None
    assert left_out_reason(board(23), config) == "deep board"
    assert left_out_reason(board(40), config) == "deep board"
    assert not is_usable(board(23), config)
    # The limit can be moved or taken away, but not set to nothing.
    assert left_out_reason(board(23), DatasetConfig(max_rounds=None)) is None
    assert left_out_reason(board(23), DatasetConfig(max_rounds=30)) is None
    assert left_out_reason(board(16), DatasetConfig(max_rounds=15)) == "deep board"
    with pytest.raises(ValueError, match="max_rounds"):
        DatasetConfig(max_rounds=0)
    # What is wrong with the draft's format is named before its depth.
    startup = board(26).model_copy(update={"scoring_type": "dynasty_2qb"})
    assert left_out_reason(startup, config) == "dynasty rankings"


def _labelled(**changes: object) -> CorpusDraft:
    draft = make_draft(PLAYERS, teams=8, rounds=2)
    return draft.model_copy(update=changes)


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({}, None),
        ({"scoring_type": "ppr"}, None),
        ({"scoring_type": "2qb"}, None),
        ({"scoring_type": "half_ppr", "platform_league_type": 0, "best_ball": True}, None),
        ({"platform_league_type": 1}, None),
        # The draft room ran on dynasty rankings, whatever the league's type says.
        ({"scoring_type": "dynasty_2qb"}, "dynasty rankings"),
        ({"scoring_type": "dynasty_ppr", "platform_league_type": 0}, "dynasty rankings"),
        (
            {"scoring_type": "Dynasty_Half_PPR", "league_kind": LeagueKind.KEEPER},
            "dynasty rankings",
        ),
        ({"scoring_type": "idp"}, "idp"),
        ({"scoring_type": "idp_1qb"}, "idp"),
        ({"roster_slots": {**LINEUP, RosterSlot.IDP_FLEX: 2}}, "idp"),
        ({"roster_slots": {**LINEUP, RosterSlot.LB: 1}}, "idp"),
        ({"roster_slots": {**LINEUP, RosterSlot.DB: 0}}, None),
        ({"platform_league_type": 3}, "unknown league type"),
        ({"platform_league_type": 3, "scoring_type": "dynasty_2qb"}, "dynasty rankings"),
        # A real crawl had a tight-end bonus of 99,999 points.
        ({"te_premium": 99999.0}, "scoring out of range"),
        ({"te_premium": 5.5}, "scoring out of range"),
        ({"ppr": 12.0}, "scoring out of range"),
        ({"ppr": -1.0}, "scoring out of range"),
        ({"ppr": 5.0, "te_premium": 3.0}, None),
    ],
)
def test_a_dynasty_or_idp_draft_under_another_name_is_not_used(
    changes: dict[str, object], problem: str | None
) -> None:
    draft = _labelled(**changes)
    assert format_problem(draft) == problem
    assert left_out_reason(draft, DatasetConfig()) == problem
    assert is_usable(draft, DatasetConfig()) == (problem is None)


def test_every_draft_left_out_has_one_short_reason() -> None:
    config = DatasetConfig()
    reasons = {
        "auction draft": _labelled(draft_type=DraftType.AUCTION),
        "mock": _labelled(league_kind=LeagueKind.MOCK),
        "dynasty league": _labelled(league_kind=LeagueKind.DYNASTY),
        "dynasty rankings": _labelled(scoring_type="dynasty_2qb"),
        "team count": make_draft(PLAYERS, teams=4, rounds=4),
        "not complete": make_draft(PLAYERS[:15], teams=8, rounds=2),
    }
    for reason, draft in reasons.items():
        assert left_out_reason(draft, config) == reason
        assert not is_usable(draft, config)
    # A mock that is asked for is still checked for its format.
    with_mocks = DatasetConfig(include_mocks=True)
    assert left_out_reason(reasons["mock"], with_mocks) is None
    dynasty_mock = _labelled(league_kind=LeagueKind.MOCK, scoring_type="dynasty_ppr")
    assert left_out_reason(dynasty_mock, with_mocks) == "dynasty rankings"
    # Whoever asks for dynasty leagues gets dynasty drafts, under either name.
    with_dynasty = DatasetConfig(
        league_kinds=frozenset({LeagueKind.REDRAFT, LeagueKind.KEEPER, LeagueKind.DYNASTY})
    )
    assert left_out_reason(reasons["dynasty league"], with_dynasty) is None
    assert left_out_reason(reasons["dynasty rankings"], with_dynasty) is None
    assert format_problem(reasons["dynasty rankings"]) == "dynasty rankings"  # still named
    assert left_out_reason(_labelled(scoring_type="idp"), with_dynasty) == "idp"
    # The first thing wrong is the one reported.
    both = _labelled(draft_type=DraftType.AUCTION, scoring_type="idp")
    assert left_out_reason(both, config) == "auction draft"


def test_a_corpus_from_before_the_new_fields_still_reads() -> None:
    old = make_draft(PLAYERS, teams=8, rounds=2).model_dump(mode="json")
    del old["platform_league_type"]
    del old["best_ball"]
    draft = CorpusDraft.model_validate(old)
    assert draft.platform_league_type is None
    assert draft.best_ball is None
    assert is_usable(draft, DatasetConfig())


def test_hash_split_is_stable_balanced_and_independent() -> None:
    drafts = [make_draft(PLAYERS, teams=8, rounds=2, draft_hash=f"d{i}") for i in range(2000)]
    assert hash_uniform(drafts[0], "x") == hash_uniform(drafts[0], "x")
    assert hash_uniform(drafts[0], "x") != hash_uniform(drafts[0], "y")
    assert all(0 <= hash_uniform(d) < 1 for d in drafts[:100])
    adp = [is_adp_draft(d, 0.5) for d in drafts]
    assert 900 < sum(adp) < 1100
    assert 200 < sum(is_adp_draft(d, 0.15) for d in drafts) < 400
    # The ADP split says nothing about the test split.
    in_test = [hash_uniform(d, "test") < 0.5 for d in drafts]
    both = sum(a and t for a, t in zip(adp, in_test, strict=True))
    assert 400 < both < 600


def test_adp_book_groups_by_season_and_scoring_with_a_fallback() -> None:
    drafts = [
        *[make_draft(PLAYERS, teams=8, rounds=2, draft_hash=f"a{i}", ppr=1.0) for i in range(4)],
        make_draft(PLAYERS, teams=8, rounds=2, draft_hash="b", ppr=0.0),
        make_draft(PLAYERS, teams=8, rounds=2, draft_hash="c", ppr=0.5, season="2025"),
    ]
    book = AdpBook.build(drafts, DatasetConfig(min_adp_drafts=3))
    assert set(book.tables) == {"2026/ppr", "2026"}  # too few drafts: no table
    assert book.tables["2026/ppr"].drafts == 4
    assert book.tables["2026"].drafts == 5
    ppr, standard, old = drafts[0], drafts[4], drafts[5]
    assert book.table_for(ppr) is book.tables["2026/ppr"]
    assert book.table_for(standard) is book.tables["2026"]  # small bucket falls back
    assert book.table_for(old) is None
    assert AdpBook.from_dict(book.to_dict()).tables == book.tables


def _week_drafts(
    week: str | None, count: int, *, reverse: bool = False, ppr: float = 1.0
) -> list[CorpusDraft]:
    players = PLAYERS[::-1] if reverse else PLAYERS
    return [
        make_draft(
            players,
            teams=8,
            rounds=2,
            draft_hash=f"{week}-{ppr}-{reverse}-{i}",
            ppr=ppr,
            start_week=week,
        )
        for i in range(count)
    ]


def _one(week: str | None, *, ppr: float = 1.0) -> CorpusDraft:
    return _week_drafts(week, 1, ppr=ppr)[0]


def test_adp_for_a_draft_only_knows_drafts_of_earlier_weeks() -> None:
    """Week 31 drafts take p0 first; from week 32 on everyone takes p15 first. A draft
    is scored with what was known before its own week, never with its own week or
    anything later."""
    w31 = _week_drafts("2026-W31", 3)
    w32 = _week_drafts("2026-W32", 3, reverse=True)
    w33 = _week_drafts("2026-W33", 3, reverse=True)
    book = AdpBook.build([*w33, *w31, *w32], DatasetConfig(min_adp_drafts=3))
    assert set(book.tables) == {
        "2026/ppr@2026-W31",
        "2026/ppr@2026-W32",
        "2026/ppr@2026-W33",
        "2026@2026-W31",
        "2026@2026-W32",
        "2026@2026-W33",
        "2026/ppr",
        "2026",
    }
    assert book.table_for(_one("2026-W31")) is None  # nothing was known before week 31
    before = {w: book.table_for(_one(f"2026-W{w}")) for w in (32, 33, 34)}
    assert before[32] is book.tables["2026/ppr@2026-W31"]
    assert before[33] is book.tables["2026/ppr@2026-W32"]
    assert before[34] is book.tables["2026/ppr@2026-W33"]
    assert [t.drafts for t in before.values() if t] == [3, 6, 9]

    def adp_of_p0(table: AdpTable | None) -> float:
        assert table is not None
        return next(e.adp for e in table.entries if e.player_id == "p0")

    # 12-team units: pick 1 of an 8-team draft is 1.5, pick 16 is 24.
    assert adp_of_p0(before[32]) == 1.5
    assert adp_of_p0(before[33]) == pytest.approx((1.5 + 24) / 2)
    assert adp_of_p0(before[34]) == pytest.approx((1.5 + 2 * 24) / 3)
    assert book.tables["2026/ppr"].entries == book.tables["2026/ppr@2026-W33"].entries


def test_adp_lookup_by_week_uses_the_latest_earlier_table_or_nothing() -> None:
    drafts = [*_week_drafts("2026-W31", 3), *_week_drafts("2026-W35", 3)]
    book = AdpBook.build(drafts, DatasetConfig(min_adp_drafts=3))
    assert book.lookup("2026", "ppr", "2026-W30") is None  # before any ADP draft
    assert book.lookup("2026", "ppr", "2026-W31") is None  # its own week does not count
    assert book.lookup("2026", "ppr", "2026-W32") is book.tables["2026/ppr@2026-W31"]
    assert book.lookup("2026", "ppr", "2026-W35") is book.tables["2026/ppr@2026-W31"]
    assert book.lookup("2026", "ppr", "2026-W36") is book.tables["2026/ppr@2026-W35"]
    assert book.lookup("2026", "ppr", "2027-W01") is book.tables["2026/ppr@2026-W35"]
    assert book.lookup("2027", "ppr", "2027-W33") is None  # another season
    # No week given (a live draft, or an undated one): the whole season.
    assert book.lookup("2026", "ppr") is book.tables["2026/ppr"]
    assert book.lookup("2026", "std") is book.tables["2026"]
    assert book.lookup("2025", "ppr") is None


def test_adp_by_week_needs_enough_drafts_so_far() -> None:
    drafts = [*_week_drafts("2026-W31", 2), *_week_drafts("2026-W32", 2)]
    book = AdpBook.build(drafts, DatasetConfig(min_adp_drafts=3))
    assert set(book.tables) == {"2026/ppr@2026-W32", "2026@2026-W32", "2026/ppr", "2026"}
    assert book.tables["2026/ppr@2026-W32"].drafts == 4  # week 31 counts from week 32 on
    assert book.table_for(_one("2026-W32")) is None  # only 2 drafts before week 32
    assert book.table_for(_one("2026-W33")) is book.tables["2026/ppr@2026-W32"]


def test_a_small_scoring_format_uses_the_seasons_table_of_the_same_weeks() -> None:
    drafts = [
        *_week_drafts("2026-W31", 3),
        *_week_drafts("2026-W32", 1, ppr=0.0),
        *_week_drafts("2026-W33", 3, ppr=0.0),
    ]
    book = AdpBook.build(drafts, DatasetConfig(min_adp_drafts=3))
    assert book.table_for(_one("2026-W33", ppr=0.0)) is book.tables["2026@2026-W32"]
    assert book.tables["2026@2026-W32"].drafts == 4
    assert book.table_for(_one("2026-W34", ppr=0.0)) is book.tables["2026/std@2026-W33"]
    assert book.tables["2026/std@2026-W33"].drafts == 4


def test_undated_drafts_only_count_in_and_only_use_whole_season_tables() -> None:
    drafts = [*_week_drafts(None, 3), *_week_drafts("2026-W32", 3, reverse=True)]
    book = AdpBook.build(drafts, DatasetConfig(min_adp_drafts=3))
    assert book.tables["2026/ppr"].drafts == 6
    assert book.tables["2026/ppr@2026-W32"].drafts == 3
    assert book.table_for(_one(None)) is book.tables["2026/ppr"]
    assert book.table_for(_one("2026-W33")) is book.tables["2026/ppr@2026-W32"]
    # A dated draft never falls back to the whole season, which knows its future.
    assert book.table_for(_one("2026-W32")) is None


def test_saving_without_history_keeps_only_whole_season_tables() -> None:
    book = AdpBook.build(_week_drafts("2026-W32", 3), DatasetConfig(min_adp_drafts=3))
    assert set(book.to_dict()) == {"2026/ppr@2026-W32", "2026@2026-W32", "2026/ppr", "2026"}
    live = AdpBook.from_dict(book.to_dict(history=False))
    assert set(live.tables) == {"2026/ppr", "2026"}
    assert live.lookup("2026", "ppr") == book.tables["2026/ppr"]


def test_drafts_with_keepers_are_left_out_of_adp() -> None:
    plain = _week_drafts("2026-W32", 3)
    with_keeper = [
        make_draft(
            PLAYERS[::-1],
            teams=8,
            rounds=2,
            draft_hash=f"k{i}",
            start_week="2026-W33",
            keepers=frozenset({9}),
        )
        for i in range(2)
    ]
    book = AdpBook.build([*plain, *with_keeper], DatasetConfig(min_adp_drafts=3))
    assert book.keeper_drafts_skipped == 2
    assert set(book.tables) == {"2026/ppr@2026-W32", "2026@2026-W32", "2026/ppr", "2026"}
    table = book.table_for(with_keeper[0])  # still gets a table to be scored with
    assert table is not None
    assert table.drafts == 3
    assert table.entries[0].player_id == "p0"  # the reversed keeper drafts had no say
    assert AdpBook.from_dict(book.to_dict()).keeper_drafts_skipped == 0  # not saved


def test_a_draft_stored_without_a_bench_gets_one_spot_per_round() -> None:
    """A Sleeper mock lists starting slots only, and older shards stored that as it
    came: nine slots for a fifteen-round draft. Read that way every team is "full"
    after nine picks; the six rounds left are its bench."""
    starters: dict[RosterSlot, int] = {
        slot: n for slot, n in LINEUP.items() if slot is not RosterSlot.BENCH
    }
    listed = sum(starters.values())
    players = [(f"p{i}", Position.RB) for i in range(8 * (listed + 6))]
    mock = make_draft(players, teams=8, rounds=listed + 6, roster_slots=starters)
    assert mock.roster_slots.get(RosterSlot.BENCH) is None
    assert mock.lineup == {**starters, RosterSlot.BENCH: 6}
    assert spec_for(mock).bench == 6
    # A bench that covers the rounds is read as listed; a shorter one is filled up.
    for bench in (2, 6, 9):
        league = make_draft(
            players,
            teams=8,
            rounds=listed + 6,
            roster_slots={**starters, RosterSlot.BENCH: bench},
        )
        assert spec_for(league).bench == max(bench, 6)
        assert league.lineup[RosterSlot.BENCH] == max(bench, 6)


def test_spec_and_universe_come_from_the_draft_itself() -> None:
    draft = make_draft(PLAYERS, teams=8, rounds=2)
    spec = spec_for(draft)
    assert spec.order.tolist() == [*range(8), *reversed(range(8))]
    assert spec.bench == LINEUP[next(s for s in LINEUP if s.value == "BN")]
    book = AdpBook.build([draft], DatasetConfig(min_adp_drafts=1))
    table = book.table_for(draft)
    assert table is not None
    universe = universe_for(draft, table)
    assert universe.size == 16  # every drafted player; fewer than the 1.5x + 40 cap


def test_synthetic_world_is_reproducible_and_mixed() -> None:
    world = make_world(managers=200, seed=1)
    assert world == make_world(managers=200, seed=1)
    assert world != make_world(managers=200, seed=2)
    assert set(world.styles) == set(STYLES)
    assert len(set(world.player_ids)) == len(world.player_ids) == len(world.positions)


def test_synthetic_drafts_are_valid_and_complete() -> None:
    drafts = small_drafts()
    assert len(drafts) == 36
    assert {d.season for d in drafts} == {"2025", "2026"}
    config = DatasetConfig()
    for draft in drafts[:6]:
        assert is_usable(draft, config)
        assert len({p.player_id for p in draft.picks}) == draft.total_picks  # nobody twice
        assert [p.team for p in draft.picks[:8]] == list(range(1, 9))
        assert [p.team for p in draft.picks[8:16]] == list(range(8, 0, -1))
    again = generate_drafts(
        small_world(), drafts=2, seasons=(2025, 2026), teams=8, rounds=10, seed=5
    )
    assert again[0] == drafts[0]


def test_synthetic_styles_behave_as_described() -> None:
    """The generator is only useful if its styles really differ."""
    world = small_world()
    style_of = dict(zip(world.managers, world.styles, strict=True))
    early_rbs: dict[str, list[int]] = {style: [] for style in STYLES}
    kickers_before_the_end = 0
    for draft in small_drafts():
        for slot, manager in draft.team_managers.items():
            assert manager is not None
            mine = [p for p in draft.picks if p.team == slot]
            early = sum(p.position is Position.RB for p in mine[:5])
            early_rbs[style_of[manager]].append(early)
            kickers_before_the_end += sum(
                p.position in (Position.K, Position.DEF) and p.round < draft.rounds - 2
                for p in mine
                if style_of[manager] == "autopick"
            )

    def mean(style: str) -> float:
        return sum(early_rbs[style]) / len(early_rbs[style])

    assert mean("rb_heavy") > mean("balanced") + 0.8
    assert mean("zero_rb") < 0.3
    assert kickers_before_the_end == 0


def test_decayed_tables_weigh_recent_weeks_more_by_calendar_weeks() -> None:
    """Week 30 drafts take p0 first; week 32 drafts take it last. With decay 0.5 a
    week-30 draft counts a quarter of a week-32 one (two calendar weeks, the empty week
    31 included), so p0's season ADP sits nearer its week-32 place."""
    w30 = _week_drafts("2026-W30", 3)
    w32 = _week_drafts("2026-W32", 3, reverse=True)
    flat = AdpBook.build([*w30, *w32], DatasetConfig(min_adp_drafts=3))
    decayed = AdpBook.build(
        [*w30, *w32], DatasetConfig(min_adp_drafts=3, adp_week_decay=0.5, adp_kept_drafts=0)
    )
    first, last = PLAYERS[0][0], PLAYERS[-1][0]

    def adp(book: AdpBook, key: str, pid: str) -> float:
        return next(e.adp for e in book.tables[key].entries if e.player_id == pid)

    # Week 32 takes p0 where week 30 took the last player.
    early, late = adp(flat, "2026/ppr@2026-W30", first), adp(flat, "2026/ppr@2026-W30", last)
    assert adp(decayed, "2026/ppr@2026-W30", first) == pytest.approx(early)  # only week 30
    flat_mid = adp(flat, "2026/ppr", first)
    want = (0.25 * early + 1.0 * late) / 1.25
    assert adp(decayed, "2026/ppr", first) == pytest.approx(want, abs=1e-2)
    assert adp(decayed, "2026/ppr", first) > flat_mid
    assert decayed.tables["2026/ppr"].drafts == 6


def test_one_late_draft_does_not_replace_the_season() -> None:
    """Three drafts in August, then one in December, 17 weeks on: at a decay of 0.2 the
    August ones would count for about a trillionth, and the season's table be that one
    draft. They keep the weight of ``adp_kept_drafts`` drafts."""
    august, december = (
        _week_drafts("2026-W30", 3),
        _week_drafts("2026-W47", 1, reverse=True),
    )
    first = PLAYERS[0][0]

    def adp(kept: int, decay: float = 0.2) -> float:
        config = DatasetConfig(min_adp_drafts=1, adp_week_decay=decay, adp_kept_drafts=kept)
        table = AdpBook.build([*august, *december], config).tables["2026/ppr"]
        return next(e.adp for e in table.entries if e.player_id == first)

    early = AdpBook.build(august, DatasetConfig(min_adp_drafts=1)).tables["2026/ppr"]
    before = next(e.adp for e in early.entries if e.player_id == first)
    alone = adp(kept=0)
    assert alone > before + 5  # that one draft's own order
    assert adp(kept=2) == pytest.approx((2 * before + alone) / 3, abs=1e-2)
    # Never more than they were worth: three drafts stay three.
    assert adp(kept=100) == pytest.approx((3 * before + alone) / 4, abs=1e-2)
    assert adp(kept=100) == pytest.approx(adp(kept=0, decay=1.0), abs=1e-2)


def test_kept_drafts_are_checked() -> None:
    with pytest.raises(ValueError, match="adp_kept_drafts"):
        DatasetConfig(adp_kept_drafts=-1)


@pytest.mark.parametrize(
    ("earlier", "later", "weeks"),
    [
        ("2026-W30", "2026-W32", 2),
        ("2026-W53", "2027-W01", 1),
        ("2026-W33", "2026-W33", 0),
        ("2026-W34", "2026-W33", 0),
    ],
)
def test_weeks_between_counts_calendar_weeks(earlier: str, later: str, weeks: int) -> None:
    assert weeks_between(earlier, later) == weeks


@pytest.mark.parametrize("decay", [0.0, 1.01])
def test_the_week_decay_is_checked(decay: float) -> None:
    with pytest.raises(ValueError, match="adp_week_decay"):
        DatasetConfig(adp_week_decay=decay)
