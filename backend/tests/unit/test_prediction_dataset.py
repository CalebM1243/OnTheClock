from __future__ import annotations

import pytest

from ontheclock.domain.enums import DraftType, LeagueKind, Position
from ontheclock.prediction.dataset import (
    AdpBook,
    DatasetConfig,
    hash_uniform,
    is_adp_draft,
    is_usable,
    spec_for,
    universe_for,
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
    book = AdpBook.build(drafts, DatasetConfig(min_bucket_drafts=3))
    assert set(book.tables) == {"2026/ppr", "2026", "2025"}  # small buckets fall back
    assert book.tables["2026/ppr"].drafts == 4
    assert book.tables["2026"].drafts == 5
    ppr, standard, old = drafts[0], drafts[4], drafts[5]
    assert book.table_for(ppr) is book.tables["2026/ppr"]
    assert book.table_for(standard) is book.tables["2026"]
    assert book.table_for(old) is book.tables["2025"]
    other_season = make_draft(PLAYERS, teams=8, rounds=2, season="2030")
    assert book.table_for(other_season) is None
    assert AdpBook.from_dict(book.to_dict()).tables == book.tables


def test_spec_and_universe_come_from_the_draft_itself() -> None:
    draft = make_draft(PLAYERS, teams=8, rounds=2)
    spec = spec_for(draft)
    assert spec.order.tolist() == [*range(8), *reversed(range(8))]
    assert spec.bench == LINEUP[next(s for s in LINEUP if s.value == "BN")]
    book = AdpBook.build([draft], DatasetConfig(min_bucket_drafts=1))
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
