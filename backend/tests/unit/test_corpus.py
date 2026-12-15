from __future__ import annotations

import gzip
import json
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ontheclock.adapters.errors import UnexpectedPayloadError
from ontheclock.adapters.sleeper.corpus import to_corpus_draft
from ontheclock.adapters.sleeper.schemas import SleeperDraft, SleeperLeague, SleeperPick
from ontheclock.domain.enums import DraftType, LeagueKind, Position, RosterSlot
from ontheclock.prediction.corpus import (
    CORPUS_VERSION,
    CorpusDraft,
    CorpusPick,
    CorpusTooNewError,
    CorpusWriter,
    UserHasher,
    read_draft_hashes,
    read_drafts,
    shard_files,
    write_drafts,
)
from tests.conftest import load_sleeper
from tests.sleeper_graph import draft_json, league_json, picks_json, user_id

HASH = UserHasher(b"0123456789abcdef-test-salt")


def make_draft(draft_hash: str = "d1", **overrides: object) -> CorpusDraft:
    fields: dict[str, object] = {
        "platform": "sleeper",
        "draft_hash": draft_hash,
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
    def test_round_trip_across_shards(self, tmp_path: Path) -> None:
        corpus = tmp_path / "corpus"
        first = write_drafts(corpus, [make_draft("a"), make_draft("b")])
        second = write_drafts(corpus, [make_draft("c")])
        assert first != second
        assert shard_files(corpus) == sorted([first, second])
        drafts = list(read_drafts(corpus))
        assert sorted(d.draft_hash for d in drafts) == ["a", "b", "c"]
        assert make_draft("a") in drafts
        assert read_draft_hashes(corpus) == {"a", "b", "c"}
        assert [d.draft_hash for d in read_drafts(first)] == ["a", "b"]  # a single shard

    def test_writer_never_appends_to_an_existing_file(self, tmp_path: Path) -> None:
        path = write_drafts(tmp_path, [make_draft("a")])
        with pytest.raises(FileExistsError):
            CorpusWriter(path)

    def test_missing_corpus(self, tmp_path: Path) -> None:
        assert list(read_drafts(tmp_path / "none")) == []
        assert read_draft_hashes(tmp_path / "none") == set()
        (tmp_path / "notes.txt").write_text("ignored")
        assert shard_files(tmp_path) == []

    def test_invalid_lines_are_skipped_or_raise(self, tmp_path: Path) -> None:
        path = tmp_path / "x.jsonl.gz"
        with gzip.open(path, "wt") as fh:
            fh.write(make_draft("a").model_dump_json() + "\n\n{not json}\n[1]\n")
        assert [d.draft_hash for d in read_drafts(tmp_path)] == ["a"]
        assert read_draft_hashes(tmp_path) == {"a"}
        with pytest.raises(ValueError, match=r"x.jsonl.gz:3"):
            list(read_drafts(tmp_path, skip_invalid=False))

    def test_skipped_lines_are_counted_in_a_warning(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = tmp_path / "x.jsonl.gz"
        with gzip.open(path, "wt") as fh:
            fh.write(make_draft("a").model_dump_json() + "\n{not json}\n[1]\n")
        assert [d.draft_hash for d in read_drafts(tmp_path)] == ["a"]
        assert "skipped 2 drafts that could not be read" in caplog.text

    def test_a_corpus_from_newer_code_fails_loudly(self, tmp_path: Path) -> None:
        """Newer code may add fields this code rejects; skipping every line would look
        like an empty corpus, so it says to update instead."""
        newer = json.loads(make_draft("a").model_dump_json())
        newer["version"] = CORPUS_VERSION + 1
        newer["a_field_from_the_future"] = 1
        with gzip.open(tmp_path / "x.jsonl.gz", "wt") as fh:
            fh.write(json.dumps(newer) + "\n")
        with pytest.raises(CorpusTooNewError, match="newer OnTheClock"):
            list(read_drafts(tmp_path))

    def test_new_drafts_carry_the_current_version_and_old_ones_still_read(
        self, tmp_path: Path
    ) -> None:
        assert make_draft("a").version == CORPUS_VERSION == 3
        old = json.loads(make_draft("old").model_dump_json())
        old["version"] = 1
        del old["scoring_table"]
        del old["platform_player_type"]
        v2 = json.loads(make_draft("v2").model_dump_json())
        v2["version"] = 2
        del v2["platform_player_type"]
        with gzip.open(tmp_path / "x.jsonl.gz", "wt") as fh:
            fh.write(json.dumps(old) + "\n" + json.dumps(v2) + "\n")
        first, second = read_drafts(tmp_path)
        assert (first.version, first.scoring_table, first.platform_player_type) == (1, None, None)
        assert (second.version, second.platform_player_type) == (2, None)

    def test_resume_after_a_hard_kill(self, tmp_path: Path) -> None:
        """A run killed without closing its shard (os._exit) leaves an unterminated gzip
        stream. The next run writes its own shard, and everything flushed stays readable."""
        corpus = tmp_path / "corpus"
        line = make_draft("killed").model_dump_json()
        script = (
            "import gzip, os, sys\n"
            "fh = gzip.open(sys.argv[1], 'xt', encoding='utf-8')\n"
            "fh.write(sys.argv[2] + '\\n'); fh.flush()\n"
            "fh.write('{\"partial'); os._exit(9)\n"
        )
        corpus.mkdir()
        result = subprocess.run(  # noqa: S603 - fixed interpreter and script
            [sys.executable, "-c", script, str(corpus / "a.jsonl.gz"), line],
            check=False,
            timeout=20,
        )
        assert result.returncode == 9
        write_drafts(corpus, [make_draft("next")])
        assert sorted(d.draft_hash for d in read_drafts(corpus)) == ["killed", "next"]
        assert read_draft_hashes(corpus) == {"killed", "next"}

    def test_garbage_shard_is_skipped(self, tmp_path: Path) -> None:
        (tmp_path / "bad.jsonl.gz").write_bytes(b"\x1f\x8b\x08\x00garbage-bytes")
        write_drafts(tmp_path, [make_draft("ok")])
        assert [d.draft_hash for d in read_drafts(tmp_path)] == ["ok"]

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
    @pytest.mark.parametrize(
        ("start_time", "month", "week"),
        [
            (None, None, None),
            (0, None, None),
            (1786000000000, "2026-08", "2026-W32"),
            (1798761600000, "2027-01", "2026-W53"),  # 1 Jan 2027 is in ISO week 53 of 2026
            (1757289600000, "2025-09", "2025-W37"),  # Monday 8 Sep 2025, 00:00 UTC
            (1757289599000, "2025-09", "2025-W36"),  # one second earlier: Sunday
            (1786000000, None, None),  # seconds, not milliseconds: reads as 1970
            (1880000000000, None, None),  # 2029: not this season or its neighbours
            (10**19, None, None),  # nonsense
        ],
    )
    def test_start_time_is_kept_as_a_month_and_an_iso_week(
        self, start_time: int | None, month: str | None, week: str | None
    ) -> None:
        users = [user_id(n) for n in range(1, 5)]
        season = month[:4] if month else "2026"
        raw = draft_json("D", users, league_id="L9") | {"start_time": start_time, "season": season}
        picks = [SleeperPick.model_validate(p) for p in picks_json("D", users)]
        draft = SleeperDraft.model_validate(raw)
        corpus = to_corpus_draft(draft, picks, league=None, hasher=HASH)
        assert (corpus.start_month, corpus.start_week) == (month, week)
        assert CorpusDraft.model_validate(corpus.model_dump(mode="json")) == corpus

    def test_a_malformed_week_is_refused(self) -> None:
        users = [user_id(n) for n in range(1, 5)]
        draft = SleeperDraft.model_validate(draft_json("D", users, league_id="L9"))
        picks = [SleeperPick.model_validate(p) for p in picks_json("D", users)]
        data = to_corpus_draft(draft, picks, league=None, hasher=HASH).model_dump(mode="json")
        with pytest.raises(ValueError, match="start_week"):
            CorpusDraft.model_validate(data | {"start_week": "2026-8"})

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
        assert corpus.draft_hash == HASH("D")
        assert corpus.start_month == "2026-08"
        assert corpus.start_week == "2026-W32"  # 6 August 2026, a Thursday
        assert corpus.team_managers == {i + 1: HASH(u) for i, u in enumerate(users)}
        assert [p.team for p in corpus.picks] == [1, 2, 3, 4, 4, 3, 2, 1]
        assert corpus.picks[2].position is Position.QB
        assert corpus.picks[0].name == "Player 1"
        assert corpus.is_complete

    def test_position_limits_are_recorded_when_the_draft_enforced_them(self) -> None:
        users = [user_id(n) for n in range(1, 5)]
        raw = draft_json("D", users, league_id="L9")
        picks = [SleeperPick.model_validate(p) for p in picks_json("D", users)]

        def limits(**settings: int) -> dict[Position, int] | None:
            draft = SleeperDraft.model_validate(raw | {"settings": raw["settings"] | settings})
            corpus = to_corpus_draft(draft, picks, league=None, hasher=HASH)
            assert CorpusDraft.model_validate(corpus.model_dump(mode="json")) == corpus
            return corpus.position_limits

        assert limits() == {}  # known: none
        assert limits(enforce_position_limits=1) == {}
        assert limits(enforce_position_limits=1, position_limit_qb=2) == {Position.QB: 2}
        assert limits(enforce_position_limits=0, position_limit_qb=2) == {}

    def test_a_corpus_written_before_position_limits_reads_as_not_known(self) -> None:
        data = make_draft().model_dump(mode="json")
        assert data.pop("position_limits") is None
        assert CorpusDraft.model_validate(data).position_limits is None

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

    def test_a_team_count_no_draft_has_is_refused(self) -> None:
        # The corpus keeps a manager per team: 10^15 of them would never finish.
        raw = draft_json("D", [user_id(n) for n in range(1, 3)])
        raw["settings"]["teams"] = 10**15
        with pytest.raises(UnexpectedPayloadError, match="draft lists 1000000000000000 teams"):
            to_corpus_draft(SleeperDraft.model_validate(raw), [], league=None, hasher=HASH)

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
        raw_ids |= {data["league_id"], data["draft_id"]}
        for raw in raw_ids - {None}:
            assert raw is not None
            assert raw not in blob
        assert json.loads(blob)["league_hash"] == HASH(data["league_id"])
