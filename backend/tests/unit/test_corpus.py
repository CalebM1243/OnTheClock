from __future__ import annotations

import gzip
import json
import stat
from pathlib import Path

import pytest

from ontheclock.adapters.sleeper.corpus import to_corpus_draft
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague, SleeperPick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import (
    CorpusDraft,
    CorpusPick,
    CorpusWriter,
    UserHasher,
    read_draft_ids,
    read_drafts,
    write_drafts,
)
from tests.conftest import load_sleeper
from tests.sleeper_graph import draft_json, league_json, picks_json, user_id

HASH = UserHasher(b"0123456789abcdef-test-salt")


def make_draft(draft_id: str = "d1", **overrides: object) -> CorpusDraft:
    fields: dict[str, object] = {
        "platform": "sleeper",
        "draft_id": draft_id,
        "season": "2026",
        "draft_type": DraftType.SNAKE,
        "league_kind": LeagueKind.REDRAFT,
        "teams": 2,
        "rounds": 1,
        "roster_slots": {RosterSlot.QB: 1},
        "team_managers": {1: "aa", 2: None},
        "picks": (
            CorpusPick(pick_no=1, round=1, team=1, player_id="p1", position=Position.QB),
            CorpusPick(pick_no=2, round=1, team=2, player_id="p2"),
        ),
    }
    fields.update(overrides)
    return CorpusDraft.model_validate(fields)


class TestCorpusDraft:
    def test_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "c.jsonl.gz"
        assert write_drafts(path, [make_draft("a"), make_draft("b")]) == 2
        assert write_drafts(path, [make_draft("c")]) == 1  # appends
        drafts = list(read_drafts(path))
        assert [d.draft_id for d in drafts] == ["a", "b", "c"]
        assert drafts[0] == make_draft("a")
        assert read_draft_ids(path) == {"a", "b", "c"}

    def test_missing_file(self, tmp_path: Path) -> None:
        assert list(read_drafts(tmp_path / "none.gz")) == []
        assert read_draft_ids(tmp_path / "none.gz") == set()

    def test_invalid_lines_are_skipped_or_raise(self, tmp_path: Path) -> None:
        path = tmp_path / "c.jsonl.gz"
        with gzip.open(path, "wt") as fh:
            fh.write(make_draft("a").model_dump_json() + "\n\n{not json}\n[1]\n")
        assert [d.draft_id for d in read_drafts(path)] == ["a"]
        assert read_draft_ids(path) == {"a"}
        with pytest.raises(ValueError, match=r"c.jsonl.gz:3"):
            list(read_drafts(path, skip_invalid=False))

    def test_truncated_file_from_a_killed_crawl(self, tmp_path: Path) -> None:
        path = tmp_path / "c.jsonl.gz"
        write_drafts(path, [make_draft("a")])
        with CorpusWriter(path) as writer:
            writer.write(make_draft("b"))
        data = path.read_bytes()
        path.write_bytes(data[:-6])  # cut the last member's trailer
        ids = [d.draft_id for d in read_drafts(path)]
        assert ids[0] == "a"

    def test_pick_order_is_validated(self) -> None:
        picks = (
            CorpusPick(pick_no=2, round=1, team=1, player_id="a"),
            CorpusPick(pick_no=1, round=1, team=2, player_id="b"),
        )
        with pytest.raises(ValueError, match="pick_no order"):
            make_draft(picks=picks)

    def test_team_is_validated(self) -> None:
        with pytest.raises(ValueError, match="team 3"):
            make_draft(picks=(CorpusPick(pick_no=1, round=1, team=3, player_id="a"),))

    @pytest.mark.parametrize(
        ("ppr", "superflex", "bucket"),
        [(1.0, False, "ppr"), (0.5, False, "half"), (0.0, True, "std-sf"), (1.0, True, "ppr-sf")],
    )
    def test_scoring_bucket(self, ppr: float, superflex: bool, bucket: str) -> None:
        assert make_draft(ppr=ppr, superflex=superflex).scoring_bucket == bucket

    def test_properties(self) -> None:
        draft = make_draft()
        assert draft.total_picks == 2
        assert draft.is_complete
        assert not draft.is_mock


class TestHasher:
    def test_stable_and_salted(self) -> None:
        other = UserHasher(b"another-salt-0123456789")
        assert HASH("123") == HASH(" 123 ")
        assert HASH("123") != other("123")
        value = HASH("123")
        assert value is not None
        assert len(value) == 16
        assert "123" not in value
        assert HASH(None) is None
        assert HASH("  ") is None

    def test_short_salt_rejected(self) -> None:
        with pytest.raises(ValueError, match="salt"):
            UserHasher(b"short")

    def test_salt_file_created_private_and_reused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(UserHasher.SALT_ENV, raising=False)
        path = tmp_path / "dir" / "salt"
        first = UserHasher.from_file(path)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert UserHasher.from_file(path)("x") == first("x")

    def test_env_overrides_file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(UserHasher.SALT_ENV, ("ab" * 16))
        hasher = UserHasher.from_file(tmp_path / "unused")
        assert hasher("x") == UserHasher(bytes.fromhex("ab" * 16))("x")
        assert not (tmp_path / "unused").exists()


class TestSleeperConversion:
    def test_league_draft(self) -> None:
        users = [user_id(n) for n in range(1, 5)]
        draft = SleeperDraft.model_validate(draft_json("D", users, league_id="L9"))
        picks = [SleeperPick.model_validate(p) for p in picks_json("D", users)]
        league = SleeperLeague.model_validate(league_json("L9", kind=1))
        corpus = to_corpus_draft(draft, picks, league=league, hasher=HASH)
        assert corpus.league_kind is LeagueKind.KEEPER
        assert corpus.ppr == 0.5
        assert corpus.scoring_bucket == "half"
        assert corpus.league_hash == HASH("L9")
        assert corpus.team_managers == {i + 1: HASH(u) for i, u in enumerate(users)}
        assert [p.team for p in corpus.picks] == [1, 2, 3, 4, 4, 3, 2, 1]
        assert corpus.picks[2].position is Position.QB
        assert corpus.picks[0].name == "Player 1"
        assert corpus.is_complete

    def test_dynasty_guess_without_league(self) -> None:
        users = [user_id(n) for n in range(1, 3)]
        raw = draft_json("D", users)
        raw["metadata"]["scoring_type"] = "dynasty_ppr"
        draft = SleeperDraft.model_validate(raw)
        corpus = to_corpus_draft(draft, [], league=None, hasher=HASH)
        assert corpus.league_kind is LeagueKind.DYNASTY
        assert corpus.roster_slots == {RosterSlot.QB: 1, RosterSlot.BENCH: 1}

    def test_traded_pick_uses_roster_team_and_duplicates_dropped(self) -> None:
        users = [user_id(n) for n in range(1, 3)]
        draft = SleeperDraft.model_validate(draft_json("D", users, rounds=1))
        raw_picks = picks_json("D", users, rounds=1)
        raw_picks[1]["roster_id"] = 1  # team 1 owns pick 2 (traded)
        raw_picks[1]["picked_by"] = ""
        raw_picks.append(dict(raw_picks[1]))  # duplicate pick_no
        raw_picks.append({**raw_picks[0], "pick_no": 3, "draft_slot": 9, "roster_id": None})
        picks = [SleeperPick.model_validate(p) for p in raw_picks]
        corpus = to_corpus_draft(draft, picks, league=None, hasher=HASH)
        assert [(p.pick_no, p.team) for p in corpus.picks] == [(1, 1), (2, 1)]
        assert not corpus.picks[1].picked_by_known

    def test_mock_and_auction_fixtures(self) -> None:
        mock = SleeperDraft.model_validate(load_sleeper("mock_linear", "draft"))
        mock_picks = [SleeperPick.model_validate(p) for p in load_sleeper("mock_linear", "picks")]
        corpus = to_corpus_draft(mock, mock_picks, league=None, hasher=HASH)
        assert corpus.is_mock
        assert corpus.league_hash is None
        assert corpus.draft_type is DraftType.LINEAR

        auction = SleeperDraft.model_validate(load_sleeper("league_auction", "draft"))
        a_picks = [SleeperPick.model_validate(p) for p in load_sleeper("league_auction", "picks")]
        league = SleeperLeague.model_validate(load_sleeper("league_auction", "league"))
        corpus = to_corpus_draft(auction, a_picks, league=league, hasher=HASH)
        assert corpus.auction_budget is not None
        assert any(p.amount for p in corpus.picks)

    def test_raw_ids_never_in_output(self) -> None:
        data = load_sleeper("league_snake_3rr", "draft")
        draft = SleeperDraft.model_validate(data)
        picks = [SleeperPick.model_validate(p) for p in load_sleeper("league_snake_3rr", "picks")]
        league = SleeperLeague.model_validate(load_sleeper("league_snake_3rr", "league"))
        blob = to_corpus_draft(draft, picks, league=league, hasher=HASH).model_dump_json()
        raw_ids = set((data.get("draft_order") or {}).keys()) | {p.picked_by for p in picks}
        raw_ids |= {data["league_id"]}
        for raw in raw_ids - {None}:
            assert raw is not None
            assert raw not in blob
        assert json.loads(blob)["league_hash"] == HASH(data["league_id"])
