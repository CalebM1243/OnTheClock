from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from ontheclock.research import store as store_module
from ontheclock.research.store import (
    MAX_PACK_CHARS,
    ResearchStore,
    SourcePack,
    StoredFinding,
    is_link,
    packs_digest,
    team_subject,
    unique_links,
)
from ontheclock.valuation.findings import Finding
from tests.research_helpers import NOW, SEASON, TODAY, links, pack_for, player


def stored(subject: str, criterion: str = "usage_role", **changes: object) -> StoredFinding:
    fields: dict[str, object] = {
        "finding": Finding(
            player_id=subject, criterion=criterion, points_pct=0.05, confidence=0.7, as_of=TODAY
        ),
        "model": "strong",
        "judged_at": NOW,
        "pack_digest": "a" * 64,
        "prompt_version": "1",
    }
    return StoredFinding.model_validate({**fields, **changes})


def test_a_pack_comes_back_as_it_was_saved(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    pack = pack_for(player(1))
    assert store.pack(SEASON, "sleeper:1") is None
    store.save_pack(pack)
    assert store.pack(SEASON, "sleeper:1") == pack
    assert (tmp_path / "2027" / "packs" / "sleeper_1.json").is_file()
    assert store.pack("2026", "sleeper:1") is None
    assert not list(tmp_path.rglob("*.tmp"))


def test_the_digest_follows_the_text_and_the_sources_only() -> None:
    pack = pack_for(player(1))
    later = pack.model_copy(update={"gathered_at": NOW + timedelta(days=1), "model": "other"})
    assert later.digest == pack.digest
    assert pack.model_copy(update={"text": pack.text + "!"}).digest != pack.digest
    assert pack.model_copy(update={"sources": pack.sources[:1]}).digest != pack.digest
    reordered = pack.model_copy(update={"sources": pack.sources[::-1]})
    assert reordered.digest == pack.digest


def test_a_set_of_packs_has_one_digest_in_any_order() -> None:
    a, b = pack_for(player(1)), pack_for(player(2))
    assert packs_digest([a, b]) == packs_digest([b, a])
    assert packs_digest([a]) != packs_digest([a, b])
    changed = b.model_copy(update={"text": "something else"})
    assert packs_digest([a, changed]) != packs_digest([a, b])


@pytest.mark.parametrize(
    "bad",
    [
        {"player_id": "../../etc/passwd"},
        {"player_id": "sleeper:../x"},
        {"player_id": "Sleeper:1"},
        {"player_id": "sleeper:"},
        {"team": "kc"},
        {"team": "../.."},
        {"season": "27"},
        {"season": "2027/.."},
        {"text": ""},
        {"text": "x" * (MAX_PACK_CHARS + 1)},
        {"sources": ("javascript:alert(1)",)},
        {"sources": ("https://example.com/a b",)},
        {"sources": ("https://example.com/",) * 81},
        {"extra": 1},
    ],
)
def test_a_pack_with_a_bad_field_is_not_a_pack(bad: dict[str, object]) -> None:
    good = pack_for(player(1)).model_dump()
    with pytest.raises(ValidationError):
        SourcePack.model_validate({**good, **bad})


@pytest.mark.parametrize("bad", ["../x", "sleeper:..", "", "sleeper", "team:kc", "a:b/c"])
def test_ids_that_are_not_ids_never_reach_a_path(tmp_path: Path, bad: str) -> None:
    store = ResearchStore(tmp_path)
    with pytest.raises(ValueError, match="not a"):
        store.pack(SEASON, bad)
    with pytest.raises(ValueError, match="not a"):
        store.finding(SEASON, bad, "usage_role")
    assert not list(tmp_path.iterdir())


def test_seasons_criteria_and_run_ids_are_checked_too(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    with pytest.raises(ValueError, match="not a season"):
        store.pack("../2027", "sleeper:1")
    with pytest.raises(ValueError, match="not a criterion"):
        store.finding(SEASON, "sleeper:1", "../usage")
    with pytest.raises(ValueError, match="not a run id"):
        store.save_run("../run", {})
    with pytest.raises(ValueError, match="not a team"):
        team_subject("kc")
    assert team_subject("KC") == "team:KC"
    assert not list(tmp_path.iterdir())


def test_a_file_that_cannot_be_read_counts_as_missing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = ResearchStore(tmp_path)
    store.save_pack(pack_for(player(1)))
    path = tmp_path / "2027" / "packs" / "sleeper_1.json"
    caplog.set_level(logging.WARNING)
    path.write_text("{ cut short")
    assert store.pack(SEASON, "sleeper:1") is None
    path.write_text(json.dumps({"player_id": "sleeper:1"}))
    assert store.pack(SEASON, "sleeper:1") is None
    path.write_bytes(b"\xff\xfe not text")
    assert store.pack(SEASON, "sleeper:1") is None
    assert len(caplog.records) == 3


def test_a_file_filed_under_the_wrong_name_is_not_trusted(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    store.save_pack(pack_for(player(2)))
    packs = tmp_path / "2027" / "packs"
    (packs / "sleeper_2.json").rename(packs / "sleeper_1.json")
    assert store.pack(SEASON, "sleeper:1") is None
    store.save_finding(SEASON, stored("sleeper:2"))
    findings = tmp_path / "2027" / "findings"
    (findings / "sleeper_2").rename(findings / "sleeper_1")
    assert store.finding(SEASON, "sleeper:1", "usage_role") is None
    assert store.findings(SEASON) == []


def test_a_file_too_large_to_be_ours_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ResearchStore(tmp_path)
    store.save_pack(pack_for(player(1)))
    monkeypatch.setattr(store_module, "MAX_FILE_BYTES", 100)
    assert store.pack(SEASON, "sleeper:1") is None


def test_a_failed_write_leaves_the_old_file_and_no_scraps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ResearchStore(tmp_path)
    pack = pack_for(player(1))
    store.save_pack(pack)

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.save_pack(pack.model_copy(update={"text": "newer text"}))
    monkeypatch.undo()
    assert store.pack(SEASON, "sleeper:1") == pack
    assert [path.name for path in (tmp_path / "2027" / "packs").iterdir()] == ["sleeper_1.json"]


def test_findings_come_back_per_player_and_criterion(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    assert store.findings(SEASON) == []
    store.save_finding(SEASON, stored("sleeper:2", "usage_role"))
    store.save_finding(SEASON, stored("sleeper:1", "usage_role"))
    store.save_finding(SEASON, stored("sleeper:1", "age_arc", escalated=True, first_confidence=0.3))
    store.save_finding(SEASON, stored(team_subject("KC"), "scheme_team"))
    store.save_finding("2026", stored("sleeper:9", "usage_role"))
    got = store.finding(SEASON, "sleeper:1", "age_arc")
    assert got is not None
    assert (got.escalated, got.first_confidence) == (True, 0.3)
    assert store.finding(SEASON, "team:KC", "scheme_team") is not None
    assert store.finding(SEASON, "sleeper:3", "usage_role") is None
    listed = [(f.player_id, f.criterion) for f in store.findings(SEASON)]
    assert listed == [
        ("sleeper:1", "age_arc"),
        ("sleeper:1", "usage_role"),
        ("sleeper:2", "usage_role"),
    ]


def test_listing_findings_skips_what_it_cannot_read(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    store.save_finding(SEASON, stored("sleeper:1", "usage_role"))
    folder = tmp_path / "2027" / "findings"
    (folder / "sleeper_1" / "age_arc.json").write_text("not json")
    (folder / "sleeper_1" / "off_field.json").write_text(json.dumps({"finding": 3}))
    (folder / "stray.txt").write_text("not a folder")
    # A finding about a subject that is not a player id, copied into a player's folder.
    odd = stored("sleeper:1", "injury_risk").model_dump(mode="json")
    odd["finding"]["player_id"] = "not a player id"
    (folder / "sleeper_1" / "injury_risk.json").write_text(json.dumps(odd))
    assert [f.criterion for f in store.findings(SEASON)] == ["usage_role"]
    # Asked for one at a time, the unreadable ones are missing, not errors.
    assert store.finding(SEASON, "sleeper:1", "age_arc") is None
    assert store.finding(SEASON, "sleeper:1", "off_field") is None
    assert store.finding(SEASON, "sleeper:1", "injury_risk") is None
    assert store.finding(SEASON, "sleeper:1", "usage_role") is not None


def test_a_stored_finding_knows_what_it_was_judged_from() -> None:
    one = stored("sleeper:1")
    assert one.fresh_for("a" * 64, "1")
    assert not one.fresh_for("b" * 64, "1")
    assert not one.fresh_for("a" * 64, "2")
    with pytest.raises(ValidationError):
        stored("sleeper:1", pack_digest="short")


def test_a_run_report_is_saved_under_its_id(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    path = store.save_run("20270820T150000Z", {"spent": "1.25"})
    assert path == tmp_path / "runs" / "20270820T150000Z.json"
    assert json.loads(path.read_text()) == {"spent": "1.25"}


def test_a_run_report_is_read_back_by_its_id(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    assert store.run("20270820T150000Z") is None  # there is none yet
    path = store.save_run("20270820T150000Z", {"spent": "1.25"})
    assert store.run("20270820T150000Z") == {"spent": "1.25"}
    for not_a_report in ("[1, 2]", "not json", '"words"'):
        path.write_text(not_a_report)
        assert store.run("20270820T150000Z") is None
    with pytest.raises(ValueError, match="run id"):
        store.run("../20270820T150000Z")


def test_links_are_plain_web_addresses() -> None:
    assert is_link("https://example.com/a?b=1")
    assert is_link("http://example.com")
    for bad in (
        "ftp://example.com",
        "example.com",
        "https://a b",
        'https://a"b',
        "https://" + "a" * 500,
    ):
        assert not is_link(bad)


def test_unique_links_keeps_the_good_ones_once_in_order() -> None:
    a, b = links("sleeper:1")
    values = [f" {a} ", "nonsense", b, a, 7]
    assert unique_links(values) == (a, b)  # type: ignore[arg-type]
    assert unique_links([a, b], limit=1) == (a,)
    assert unique_links([]) == ()


def test_a_player_cannot_take_a_teams_place(tmp_path: Path) -> None:
    # "team:KC" is where the Chiefs' own finding lives. An id of that shape is never a
    # player's, or his files would land on the team's.
    store = ResearchStore(tmp_path)
    good = pack_for(player(1)).model_dump()
    with pytest.raises(ValidationError):
        SourcePack.model_validate({**good, "player_id": "team:KC"})
    with pytest.raises(ValueError, match="not a player id"):
        store.pack(SEASON, "team:KC")
    assert store.finding(SEASON, "team:KC", "scheme_team") is None  # a team's, and allowed
    assert not list(tmp_path.iterdir())


def test_a_file_nested_too_deep_to_parse_counts_as_missing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = ResearchStore(tmp_path)
    store.save_pack(pack_for(player(1)))
    path = tmp_path / "2027" / "packs" / "sleeper_1.json"
    path.write_text("[" * 100_000)
    with pytest.raises(RecursionError):
        json.loads(path.read_text())
    caplog.set_level(logging.WARNING)
    assert store.pack(SEASON, "sleeper:1") is None
    assert "cannot be read" in caplog.text


# ------------------------------------------------------------- current findings


def test_current_findings_are_those_judged_from_todays_notes_with_todays_prompt(
    tmp_path: Path,
) -> None:
    store = ResearchStore(tmp_path)
    for number in (1, 2, 3):
        store.save_pack(pack_for(player(number)))
    digest = {n: pack_for(player(n)).digest for n in (1, 2, 3)}
    store.save_finding(SEASON, stored("sleeper:1", pack_digest=digest[1], prompt_version="2"))
    store.save_finding(
        SEASON, stored("sleeper:1", "age_arc", pack_digest=digest[1], prompt_version="1")
    )  # an older prompt
    store.save_finding(SEASON, stored("sleeper:2", pack_digest=digest[3], prompt_version="2"))
    store.save_finding(SEASON, stored("sleeper:4", pack_digest=digest[1], prompt_version="2"))
    current, stale, disputed = store.current_findings(SEASON, "2")
    assert disputed == 0
    assert [(one.player_id, one.criterion) for one in current] == [("sleeper:1", "usage_role")]
    assert stale == 3  # the older prompt, another pack's digest, no pack at all
    # Every one of them is still in the plain list.
    assert len(store.findings(SEASON)) == 4
    assert store.current_findings("2026", "2") == ([], 0, 0)


def test_a_finding_goes_stale_when_its_players_notes_are_gathered_again(tmp_path: Path) -> None:
    store = ResearchStore(tmp_path)
    pack = pack_for(player(1))
    store.save_pack(pack)
    store.save_finding(SEASON, stored("sleeper:1", pack_digest=pack.digest))
    assert store.current_findings(SEASON, "1")[1] == 0
    store.save_pack(pack_for(player(1), text="Other made-up notes. " * 30))
    assert store.current_findings(SEASON, "1") == ([], 1, 0)


def test_a_teams_finding_is_judged_by_its_prompt_alone(tmp_path: Path) -> None:
    # It was made from several players' notes at once; only a run's plan knows which.
    store = ResearchStore(tmp_path)
    store.save_finding(SEASON, stored("sleeper:1", "scheme_team", pack_digest="b" * 64))
    store.save_finding(SEASON, stored("sleeper:2", "scheme_team", prompt_version="0"))
    current, stale, _ = store.current_findings(SEASON, "1", {"scheme_team"})
    assert ([one.player_id for one in current], stale) == (["sleeper:1"], 1)
    # Unless it is named as a team's, it is held to its player's notes like any other.
    assert store.current_findings(SEASON, "1") == ([], 2, 0)
