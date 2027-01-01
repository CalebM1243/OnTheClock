from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.cli import main
from ontheclock.news import audit, audit_report, audit_run, extract
from ontheclock.news.audit_report import report, wilson
from ontheclock.news.batches import Item, Player
from ontheclock.news.events import (
    CLASSES,
    NICKNAMES,
    EventClass,
    EventError,
    parse_event,
    parse_events,
)
from ontheclock.news.evidence import EvidenceStore
from ontheclock.news.extract import Limits
from tests.unit.news.fake_claude import (
    CUTOFF,
    DAY_URL,
    GOOD_DEN,
    GOOD_KC,
    ITEMS,
    JORDAN,
    WEEK_1,
    Fake,
    build_store,
    injury,
    make_fake,
    news,
    say,
)

SPARE = "Sam Sample signs autographs"

# the stand-in program answers extraction by team; an audit call is told apart by its data
JUDGE = """
if '"case"' in prompt:
    cases = json.loads(prompt.split("<data>")[1].split("</data>")[0])
    log = home / "judged"
    log.mkdir(exist_ok=True)
    number = len(list(log.glob("*.json")))
    system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text()
    (log / f"{number:03}.json").write_text(json.dumps({"prompt": prompt, "system": system}))
    mode = scenario.get("judge", "honest")
    out = []
    for case in cases:
        if "claim" in case:
            claim = case["claim"]
            right = claim["class"] == "injury" and claim.get("detail") == "out_short" and (
                claim["player"].split()[0] in case["evidence"][0]["quote"])
            verdict = "supported" if right or mode == "agreeable" else "not_supported"
            out.append({"case": case["case"], "verdict": verdict, "reason": "read it"})
        else:
            out.append({"case": case["case"], "verdict": "missed", "class": "camp_report",
                        "reason": "<b>new</b>"})
    text = json.dumps(out)
    if mode == "silent" or (mode == "once" and number == 0):
        text = "no"
    init = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": [],
            "apiKeySource": "none", "model": argv[argv.index("--model") + 1]}
    print(json.dumps(init))
    if mode == "limit":
        print(json.dumps({"type": "result", "is_error": True, "result": "usage limit reached",
                          "api_error_status": 429, "usage": {}}))
        sys.exit(1)
    print(json.dumps({"type": "result", "is_error": False, "result": text,
                      "usage": {"input_tokens": 1, "output_tokens": 1}}))
    sys.exit(0)
"""


def rng(seed: int = 0) -> random.Random:
    return random.Random(seed)  # noqa: S311 - a repeatable draw, not a secret


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    made = make_fake(tmp_path / "fake")
    program = Path(made.program)
    script = program.read_text().replace(
        "named = re.search(", JUDGE.lstrip() + "named = re.search("
    )
    program.write_text(script)
    return made


@pytest.fixture
def out(tmp_path: Path, fake: Fake) -> Path:
    path = tmp_path / "news"
    build_store(path, [*ITEMS, news(3, SPARE, "00-2")])
    fake.set(teams={"KC": [say(GOOD_KC)], "DEN": [say(GOOD_DEN)]})
    request = extract.Request(
        path, CUTOFF, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1
    )
    assert extract.extract(request).code == 0
    return path


def run_id(out: Path) -> str:
    (only,) = (out / "runs").glob("2026*")
    return only.name


def request(out: Path, fake: Fake, **changes: Any) -> audit_run.Request:
    base = audit_run.Request(out, (run_id(out),), program=fake.program, limits=Limits(parallel=1))
    return replace(base, **changes)


def judged(fake: Fake) -> list[dict[str, str]]:
    return [json.loads(p.read_text()) for p in sorted((fake.home / "judged").glob("*.json"))]


def page(out: Path) -> str:
    (path,) = (out / "audits").glob("*/report.md")
    return path.read_text()


def data(out: Path) -> audit.RunData:
    return audit.read_runs(EvidenceStore(out), [run_id(out)])


def event(number: int, event_class: str = "injury", **changes: Any) -> Any:
    raw = {
        "class": event_class,
        "player_id": str(number),
        "player_name": f"Player Number{number}",
        "confidence": "medium",
        "evidence": [{"seq": 2, "item": 1, "url": DAY_URL, "quote": "some quoted words"}],
    }
    if event_class == "injury":
        raw["detail"] = "out_short"
    return parse_event({k: v for k, v in (raw | changes).items() if v is not None})


# ---------------------------------------------------------------- the draws


def test_every_class_gets_its_floor_and_the_rest_is_shared_in_proportion() -> None:
    take = audit.allocate({"a": 1000, "b": 300, "c": 4})
    assert take["c"] == 4
    assert sum(take.values()) == 200
    assert take == {"a": 144, "b": 52, "c": 4}
    assert audit.allocate({"a": 20, "b": 3}) == {"a": 20, "b": 3}
    assert audit.allocate({"a": 16, "b": 16, "c": 16}, total=20, least=15) == {
        "a": 15, "b": 15, "c": 15
    }  # fmt: skip
    assert sum(audit.allocate({"a": 40, "b": 40, "c": 40}, total=100, least=15).values()) == 100


def test_the_sample_is_stratified_and_repeats_with_its_seed() -> None:
    events = [event(n) for n in range(300)] + [event(n, "retirement") for n in range(300, 305)]
    first = audit.sample_events(events, rng(1))
    assert first == audit.sample_events(events, rng(1))
    assert first != audit.sample_events(events, rng(2))
    assert len({e.id for e in first}) == 200
    assert sum(e.event_class is EventClass.RETIREMENT for e in first) == 5


def test_planted_events_differ_from_their_source_in_the_named_way(out: Path) -> None:
    found = data(out)
    planted = audit.plant(found.events, found, rng())
    kinds = [kind for kind, _ in planted]
    assert {kind: kinds.count(kind) for kind in kinds} == {"class": 2, "detail": 2, "player": 2}
    originals = {(e.event_class, e.key, e.detail) for e in found.events}
    for kind, wrong in planted:
        assert (wrong.event_class, wrong.key, wrong.detail) not in originals
        if kind == "class":
            assert wrong.event_class is EventClass.SUSPENSION
        if kind == "detail":
            assert wrong.detail == "out_for_season"
        if kind == "player":
            quote = wrong.evidence[0].quote
            assert wrong.player_name is not None
            assert wrong.player_name.split()[-1] not in quote


def test_every_class_and_detail_can_be_planted_wrong(out: Path) -> None:
    found = data(out)
    for event_class, (_, details) in CLASSES.items():
        assert audit._WRONG_CLASS[event_class] is not event_class
        new = audit._WRONG_CLASS[event_class]
        choices = CLASSES[new][1]
        assert audit._WRONG_CLASS_DETAIL.get(new) in (choices or (None,))
        for detail in details or ():
            changed = audit._wrong_detail(
                replace(event(1), event_class=event_class, detail=detail), found, rng()
            )
            assert changed is not None
            assert changed.detail in (details or ())
            assert changed.detail != detail
    for games in range(1, 18):
        one = event(1, "suspension", games=games)
        changed = audit._wrong_detail(one, found, rng())
        assert changed is not None
        assert changed.games in range(1, 18)
        assert changed.games != games
    assert audit._wrong_detail(event(1, "retirement"), found, rng()) is None


def test_a_team_event_is_given_a_team_the_text_does_not_name(out: Path) -> None:
    found = data(out)
    team = parse_event(
        {
            "class": "coaching_change",
            "team": "KC",
            "detail": "head_coach",
            "confidence": "high",
            "evidence": [{"seq": 2, "item": 1, "url": DAY_URL, "quote": "Jordan Example"}],
        }
    )
    wrong = audit._wrong_subject(team, found, rng())
    assert wrong is not None
    assert wrong.team != "KC"


def test_recall_takes_only_articles_no_event_cites(out: Path) -> None:
    (case,) = audit.recall_cases(data(out), rng())
    assert case["title"] == SPARE
    assert case["players"] == [{"name": "Sam Sample", "team": "KC"}]
    assert case["already_recorded"] == []


# ---------------------------------------------------------------- the run


def test_an_audit_asks_reports_and_hides_what_is_planted(out: Path, fake: Fake) -> None:
    outcome = audit_run.run_audit(request(out, fake))
    # two events cannot give thirty planted mistakes: the judge check cannot pass
    assert outcome.code == 2, outcome.lines
    assert "DOES NOT COUNT" in outcome.lines[1]
    calls = judged(fake)
    assert len(calls) == 2
    assert "planted" not in calls[0]["prompt"]
    assert "out_for_season" in calls[0]["system"]
    assert "retirement" in calls[1]["system"]
    text = page(out)
    assert "Judge check: caught 6 of 6" in text
    assert "Items with a missed event: 1/1 = 100.0%" in text
    assert "judge: &lt;b>new&lt;/b>" in text
    assert SPARE in text


def test_a_finished_audit_is_not_asked_again(out: Path, fake: Fake) -> None:
    audit_run.run_audit(request(out, fake))
    again = audit_run.run_audit(request(out, fake))
    assert len(judged(fake)) == 2
    assert again.lines[2] == "this invocation made 0 call(s)"


def test_an_unreadable_answer_is_retried(out: Path, fake: Fake) -> None:
    fake.set(judge="once")
    outcome = audit_run.run_audit(request(out, fake))
    assert outcome.code == 2
    assert len(judged(fake)) == 3


def test_cases_without_an_answer_are_reported_and_asked_next_time(out: Path, fake: Fake) -> None:
    fake.set(judge="silent")
    outcome = audit_run.run_audit(request(out, fake))
    assert outcome.code == 1
    assert "INCOMPLETE" in outcome.lines[1]
    assert len(judged(fake)) == 6
    fake.set()
    assert audit_run.run_audit(request(out, fake)).code == 2


def test_the_usage_limit_stops_the_audit(out: Path, fake: Fake) -> None:
    fake.set(judge="limit")
    outcome = audit_run.run_audit(request(out, fake))
    assert outcome.code == 3, outcome.lines
    assert len(judged(fake)) == 1


def test_the_call_cap_stops_the_audit(out: Path, fake: Fake) -> None:
    outcome = audit_run.run_audit(request(out, fake, limits=Limits(parallel=1, run_calls=1)))
    assert outcome.code == 4
    assert len(judged(fake)) == 1


def test_the_judge_may_not_be_the_extracting_model(out: Path, fake: Fake) -> None:
    with pytest.raises(EventError, match="must not be the model"):
        audit_run.run_audit(request(out, fake, model=extract.DEFAULT_MODEL))


def test_a_run_changed_after_it_was_logged_is_refused(out: Path) -> None:
    path = out / "runs" / run_id(out) / "agents" / "KC-1.json"
    path.write_text(path.read_text().replace("out_short", "out_long"))
    with pytest.raises(EventError, match="does not match the manifest"):
        data(out)
    manifest = out / "runs" / run_id(out) / "manifest.json"
    manifest.write_text(manifest.read_text() + " ")
    with pytest.raises(EventError, match="not the one in the evidence log"):
        data(out)


def test_an_unknown_run_is_refused(out: Path) -> None:
    for name in ("nope", "../runs"):
        with pytest.raises(EventError, match="no run"):
            audit.read_runs(EvidenceStore(out), [name])


def test_only_events_a_second_read_also_reports_are_kept(out: Path) -> None:
    found = data(out)
    mine = run_id(out)
    other = replace(found, by_run={mine: found.by_run[mine][:1]})
    kept = audit.agreeing(found, other)
    assert kept.events == list(found.by_run[mine][:1])
    assert kept.by_run == {mine: found.by_run[mine][:1]}


def test_only_valid_answers_count() -> None:
    asked = frozenset({"r1", "r2", "r3"})
    answers = [
        {"case": "r1", "verdict": "none"},
        {"case": "r1", "verdict": "missed", "class": "injury"},
        {"case": "r2", "verdict": "missed", "class": "gossip"},
        {"case": "r3", "verdict": "supported"},
        {"case": "r9", "verdict": "none"},
        {"case": ["r2"], "verdict": "none"},
        "r2",
    ]
    text = f"```json\n{json.dumps(answers)}\n```"
    assert audit_run.read_answers("recall", text, asked) == {
        "r1": {"verdict": "none", "reason": ""}
    }
    assert audit_run.read_answers("recall", "{}", asked) == {}


def test_dry_run_counts_and_writes_nothing(
    out: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["news", "audit", "--out", str(out), "--run", run_id(out), "--dry-run"])
    assert code == 0
    assert "2 events and 6 planted mistakes, 1 items for recall" in capsys.readouterr().out
    assert not (out / "audits").exists()
    assert main(["news", "audit", "--out", str(out), "--run", "nope"]) == 1


# ---------------------------------------------------------------- the pass marks


def plan(supported: dict[str, tuple[int, int]], caught: int) -> tuple[dict[str, Any], Any]:
    cases, answers = [], {}
    article = {"title": "t", "desc": "d", "published": "p", "quote": "q"}
    for name, (hits, total) in supported.items():
        for n in range(total):
            case = f"{name}{n}"
            cases.append(
                {"case": case, "planted": "", "class": name, "claim": {}, "evidence": [article]}
            )
            answers[case] = {"verdict": "supported" if n < hits else "unclear", "reason": ""}
    for n in range(30):
        case = f"x{n}"
        cases.append(
            {"case": case, "planted": "class", "class": "a", "claim": {}, "evidence": [article]}
        )
        answers[case] = {"verdict": "unclear" if n < caught else "supported", "reason": ""}
    saved = {
        "runs": ["r"], "models": ["m"], "judge": "j", "seed": 1, "recall": [],
        "population": {name: total for name, (_, total) in supported.items()},
        "precision": cases,
    }  # fmt: skip
    return saved, answers


@pytest.mark.parametrize(
    ("supported", "caught", "ok", "says"),
    [
        ({"a": (95, 100)}, 27, True, "PASS"),
        ({"a": (94, 100)}, 30, False, "FAIL"),
        ({"a": (100, 100)}, 26, False, "DOES NOT COUNT"),
        ({"a": (180, 180), "b": (17, 20)}, 30, False, "tighten or switch off: b"),
        ({"a": (180, 180), "b": (18, 20)}, 30, True, "PASS"),
        ({"a": (100, 100)}, 27, True, "PASS"),
    ],
)
def test_the_pass_marks(
    supported: dict[str, tuple[int, int]], caught: int, ok: bool, says: str
) -> None:
    verdict, _ = report(*plan(supported, caught))
    assert verdict.ok is ok
    assert says in verdict.text


def test_the_weighted_share_follows_the_class_sizes() -> None:
    saved, answers = plan({"a": (10, 10), "b": (5, 10)}, 30)
    saved["population"] = {"a": 900, "b": 100}
    _, text = report(saved, answers)
    assert "Weighted to every event by class: 95.0%." in text


def test_wilson_interval() -> None:
    low, high = wilson(95, 100)
    assert (round(low, 3), round(high, 3)) == (0.888, 0.978)
    assert wilson(0, 0) == (0.0, 1.0)


def test_the_judge_sees_the_classes_the_agents_saw() -> None:
    text = audit_run.class_definitions()
    assert all(c.value in text for c in EventClass)
    assert re.search(r"back_by_week_1", text)


def test_unfinished_batches_are_said_out_loud(tmp_path: Path, fake: Fake) -> None:
    out = tmp_path / "half"
    build_store(out)
    fake.set(teams={"KC": [say(GOOD_KC)], "DEN": [{"die": True}]})
    extract.extract(
        extract.Request(out, CUTOFF, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1)
    )
    assert data(out).unfinished == 1
    audit_run.run_audit(request(out, fake))
    assert "1 batch(es) of these runs are unfinished" in page(out)


def test_a_weak_large_class_cannot_hide_behind_strong_small_ones() -> None:
    saved, answers = plan({"a": (92, 100), "b": (100, 100)}, 30)
    saved["population"] = {"a": 900, "b": 100}
    verdict, _ = report(saved, answers)  # 96% of the sample, 92.8% of the events
    assert not verdict.ok
    assert verdict.text.startswith("FAIL")


def test_one_planted_mistake_short_of_thirty_does_not_count() -> None:
    saved, answers = plan({"a": (100, 100)}, 30)
    saved["precision"].pop()
    verdict, _ = report(saved, answers)
    assert not verdict.ok
    assert "caught 29 of 29" in verdict.text


# ---------------------------------------------------------------- what is planted


def made_up(*items: tuple[str, str], roster: tuple[tuple[str, str], ...]) -> audit.RunData:
    """A run whose items are ``(title, desc)`` and whose roster is ``(name, team)``."""
    stored = datetime(2026, 8, 14, tzinfo=UTC)
    return audit.RunData(
        [],
        {
            (2, n): Item(2, n, DAY_URL, stored, title, desc, ())
            for n, (title, desc) in enumerate(items, 1)
        },
        {str(n): Player(str(n), name, "WR", team) for n, (name, team) in enumerate(roster, 1)},
        {(2, n): "2026-08-21" for n in range(1, len(items) + 1)},
        frozenset(),
    )


def team_event(team: str = "KC") -> Any:
    return event(
        1, "coaching_change", player_id=None, player_name=None, team=team, detail="head_coach"
    )


def test_a_planted_player_is_never_named_in_the_cited_text() -> None:
    found = made_up(
        ("Number1 hurt", "Titled Person and Alex Shared watch"),
        roster=(
            ("Player Number1", "KC"),
            ("Titled Person", "KC"),  # named in full
            ("Jamie Shared", "KC"),  # his surname is in the text
            ("Far Away", "DEN"),
            ("Near Enough", "KC"),
        ),
    )
    for seed in range(20):
        wrong = audit._wrong_subject(event(1), found, rng(seed))
        assert wrong is not None
        assert (wrong.player_id, wrong.player_name) == ("5", "Near Enough")


def test_another_teams_player_is_taken_when_his_own_has_none() -> None:
    found = made_up(("news", "more"), roster=(("Player Number1", "KC"), ("Far Away", "DEN")))
    wrong = audit._wrong_subject(event(1), found, rng())
    assert wrong is not None
    assert wrong.player_name == "Far Away"
    alone = made_up(("news", "more"), roster=(("Player Number1", "KC"),))
    assert audit._wrong_subject(event(1), alone, rng()) is None


def test_a_planted_team_is_one_the_text_does_not_name() -> None:
    named = [nick for team, nick in NICKNAMES.items() if team not in ("KC", "DEN")]
    found = made_up(("news", " ".join(named).title()), roster=())
    for seed in range(10):
        wrong = audit._wrong_subject(team_event(), found, rng(seed))
        assert wrong is not None
        assert wrong.team == "DEN"


def test_planted_suspensions_and_games_are_really_wrong() -> None:
    found = made_up(("a", "b"), roster=())
    injured = audit._wrong_class(event(1), found, rng())
    assert injured.event_class is EventClass.SUSPENSION
    assert (injured.games, injured.detail) == (6, None)
    for games in range(1, 18):
        wrong = audit._wrong_detail(event(1, "suspension", games=games), found, rng())
        assert wrong is not None
        assert wrong.games == (games + 7) % 17 + 1
        assert wrong.games is not None
        assert abs(wrong.games - games) >= 8  # plainly another length


def test_the_claim_shown_to_the_judge_has_every_part() -> None:
    assert audit._claim(event(1, team="KC")) == {
        "class": "injury",
        "player": "Player Number1",
        "team": "KC (Chiefs)",
        "detail": "out_short",
    }
    assert audit._claim(event(1, "suspension", games=4)) == {
        "class": "suspension",
        "player": "Player Number1",
        "games": 4,
    }


def test_recall_lists_exactly_the_events_about_its_players_and_teams() -> None:
    found = made_up(("cited", ""), ("spare", ""), roster=(("Player Number1", "KC"),))
    spare = replace(found.items[(2, 2)], players=("1",))
    mine, theirs, team = event(1), event(2), team_event()
    found = replace(
        found,
        events=[mine, theirs, team, team_event("DEN")],
        items={(2, 1): found.items[(2, 1)], (2, 2): spare},
    )
    (case,) = audit.recall_cases(found, rng())
    assert case["title"] == "spare"
    assert case["already_recorded"] == [audit._claim(mine), audit._claim(team)]


# ---------------------------------------------------------------- provenance


def test_only_a_run_line_vouches_for_a_manifest(out: Path) -> None:
    store = EvidenceStore(out)
    manifest = out / "runs" / run_id(out) / "manifest.json"
    manifest.write_text(manifest.read_text() + " ")
    # the changed bytes under the run's address, but not logged by a run
    later = store.records()[-1].fetched_at
    store.append("elsewhere", extract.RUN_URL + run_id(out), manifest.read_bytes(), later)
    with pytest.raises(EventError, match="not the one in the evidence log"):
        data(out)


def test_an_item_the_log_can_no_longer_give_stops_the_audit(
    out: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audit, "read_items", lambda *_: ([], 0))
    with pytest.raises(EventError, match="3 item"):
        data(out)


# ------------------------------------------- what the judge sees and what passes (#1245)

CAMP = injury("101", "Jordan Example", JORDAN) | {"class": "camp_report", "detail": "positive"}


@pytest.fixture
def passable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The small log yields six planted mistakes, not thirty."""
    monkeypatch.setattr(audit_report, "PLANTED", 6)
    monkeypatch.setattr(audit_report, "JUDGE_CATCHES", 6)


def finals(out: Path) -> list[Path]:
    return sorted((out / "audits").glob("*/final-*.json"))


@pytest.mark.usefixtures("passable")
def test_a_pass_writes_each_runs_events_and_prints_their_hashes(out: Path, fake: Fake) -> None:
    outcome = audit_run.run_audit(request(out, fake))
    assert outcome.code == 0, outcome.lines
    (final,) = finals(out)
    assert final.name == f"final-{run_id(out)}.json"
    events = json.loads(final.read_text())
    assert sorted(e["player_id"] for e in events) == ["101", "103"]
    parsed, rejected = parse_events(final.read_text())
    assert len(parsed) == 2
    assert not rejected
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    assert any(line.endswith(f"sha256 {digest}") for line in outcome.lines)
    assert f"| {run_id(out)} | 2/2 = 100.0%" in page(out)


@pytest.mark.usefixtures("passable")
def test_nothing_is_written_without_a_pass(out: Path, fake: Fake) -> None:
    fake.set(judge="agreeable")  # catches no planted mistake
    assert audit_run.run_audit(request(out, fake)).code == 2
    assert not finals(out)


@pytest.mark.usefixtures("passable")
def test_a_class_that_is_off_is_neither_sampled_nor_written(tmp_path: Path, fake: Fake) -> None:
    out = tmp_path / "camp"
    build_store(out, [*ITEMS, news(3, SPARE, "00-2")])
    fake.set(teams={"KC": [say(GOOD_KC, CAMP)], "DEN": [say(GOOD_DEN)]})
    extract.extract(
        extract.Request(out, CUTOFF, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1)
    )
    failed = audit_run.run_audit(request(out, fake))
    assert failed.code == 2, failed.lines
    assert not finals(out)
    passed = audit_run.run_audit(request(out, fake, off=("camp_report",)))
    assert passed.code == 0, passed.lines
    (final,) = finals(out)
    assert [e["class"] for e in json.loads(final.read_text())] == ["injury", "injury"]
    report_text = (final.parent / "report.md").read_text()
    assert "Switched off, neither sampled nor in the final files: camp_report." in report_text
    saved = json.loads((final.parent / "plan.json").read_text())
    assert saved["population"] == {"injury": 2}
    assert {c["class"] for c in saved["precision"] if not c["planted"]} == {"injury"}


@pytest.mark.parametrize("name", ["injury", "suspension", "role_change"])
def test_the_classes_of_the_main_question_cannot_be_off(
    out: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["news", "audit", "--out", str(out), "--run", run_id(out), "--off", name, "--dry-run"]
    assert main(args) == 1
    assert "cannot be switched off" in capsys.readouterr().err


def test_the_judge_is_told_when_an_item_was_stored_and_week_1_starts(out: Path, fake: Fake) -> None:
    audit_run.run_audit(request(out, fake))
    for call in judged(fake):
        cases = json.loads(call["prompt"].split("<data>")[1].split("</data>")[0])
        for case in cases:
            for article in case.get("evidence", [case]):
                assert article["stored_at"] == "2026-08-14T12:00:00+00:00"
                assert article["week_1_starts"] == "2026-09-09"
            assert "runs" not in case
        assert 'or from "stored_at" when that is' in " ".join(call["system"].split())


def test_runs_told_different_week_1_dates_are_not_audited_together(out: Path, fake: Fake) -> None:
    first = run_id(out)
    other = extract.Request(
        out,
        CUTOFF,
        program=fake.program,
        limits=Limits(parallel=1),
        week_1=WEEK_1 + timedelta(days=1),
        read=2,
    )
    assert extract.extract(other).code == 0
    (second,) = [p.name for p in (out / "runs").glob("2026*") if p.name != first]
    with pytest.raises(EventError, match="different starts of week 1"):
        audit.read_runs(EvidenceStore(out), [first, second])


def test_a_run_from_before_week_1_was_recorded_still_opens(out: Path) -> None:
    path = out / "runs" / run_id(out) / "plan.json"
    saved = json.loads(path.read_text())
    for name in ("week_1_starts", "read", "listings"):
        del saved[name]
    path.write_text(json.dumps(saved))
    found = data(out)
    assert len(found.events) == 2
    assert set(found.week_1.values()) == {""}


def second_read(out: Path, fake: Fake, *kc: dict[str, Any], **changes: Any) -> str:
    """Another run over the store's news, and its id."""
    before = {p.name for p in (out / "runs").glob("2026*")}
    fake.set(teams={"KC": [say(*kc)], "DEN": [say(GOOD_DEN)]})
    again = extract.Request(
        out, CUTOFF, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1, read=2
    )
    assert extract.extract(replace(again, **changes)).code == 0
    (new,) = {p.name for p in (out / "runs").glob("2026*")} - before
    return new


def test_a_pass_with_a_second_read_writes_only_what_both_reported(
    out: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audit_report, "PLANTED", 3)  # one agreed event yields three
    monkeypatch.setattr(audit_report, "JUDGE_CATCHES", 3)
    first = run_id(out)
    second = second_read(out, fake)  # it reports the DEN injury and not the KC one
    outcome = audit_run.run_audit(
        audit_run.Request(
            out,
            (first,),
            agree_with=(second,),
            program=fake.program,
            limits=Limits(parallel=1),
        )
    )
    assert outcome.code == 0, outcome.lines
    (final,) = finals(out)
    assert [e["player_id"] for e in json.loads(final.read_text())] == ["103"]


@pytest.mark.parametrize(
    "changes", [{"cutoff": CUTOFF + timedelta(days=1)}, {"since": CUTOFF - timedelta(days=30)}]
)
def test_only_the_second_read_of_the_same_news_confirms(
    out: Path, fake: Fake, changes: dict[str, Any]
) -> None:
    first = run_id(out)
    second = second_read(out, fake, GOOD_KC, **changes)
    store = EvidenceStore(out)
    with pytest.raises(EventError, match="no second read with the same cutoff"):
        audit.agreeing(audit.read_runs(store, [first]), audit.read_runs(store, [second]))


def test_one_windows_second_read_never_confirms_anothers_events(out: Path) -> None:
    found = data(out)
    mine = run_id(out)
    kept = found.by_run[mine]
    later = (CUTOFF + timedelta(days=31), CUTOFF)
    both = replace(
        found,
        by_run={mine: kept, "later": kept},
        windows={mine: found.windows[mine], "later": later},
    )
    other = replace(
        found,
        by_run={"a": (), "b": kept},
        windows={"a": found.windows[mine], "b": later},
    )
    agreed = audit.agreeing(both, other)
    assert agreed.by_run == {mine: (), "later": kept}


def test_a_second_read_told_another_week_1_is_refused(out: Path, fake: Fake) -> None:
    first = run_id(out)
    second = second_read(out, fake, GOOD_KC, week_1=WEEK_1 + timedelta(days=1))
    with pytest.raises(EventError, match="different start of week 1"):
        audit_run.make_plan(
            audit_run.Request(out, (first,), agree_with=(second,), program=fake.program)
        )


def test_each_sampled_event_is_counted_for_its_own_run(out: Path, fake: Fake) -> None:
    first = run_id(out)
    later = CUTOFF + timedelta(days=1)
    other = news(4, "Sam Sample hurts his knee", "00-2")
    EvidenceStore(out).append(
        "gdelt.gal",
        DAY_URL.replace("0814", "0815"),
        (json.dumps(other) + "\n").encode(),
        datetime.now(UTC),
    )
    knee = injury("102", "Sam Sample", "Sam Sample hurts his knee", seq=4, item=4)
    knee["evidence"][0]["url"] = DAY_URL.replace("0814", "0815")
    fake.set(teams={"KC": [say(knee)]})
    again = extract.Request(
        out, later, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1
    )
    assert extract.extract(again).code == 0
    (second,) = {p.name for p in (out / "runs").glob("2026*")} - {first}
    _, saved = audit_run.make_plan(audit_run.Request(out, (first, second), program=fake.program))
    cases = [c for c in saved["precision"] if not c["planted"]]
    assert sorted((c["claim"]["player"], c["runs"] == [first]) for c in cases) == [
        ("Casey Placeholder", True),
        ("Jordan Example", True),
        ("Sam Sample", False),
    ]
    assert [c["runs"] for c in cases if c["claim"]["player"] == "Sam Sample"] == [[second]]


def test_recall_still_knows_what_a_switched_off_class_recorded(tmp_path: Path, fake: Fake) -> None:
    out = tmp_path / "camp"
    build_store(out, [*ITEMS, news(3, "Jordan Example signs autographs", "00-1")])
    fake.set(teams={"KC": [say(GOOD_KC, CAMP)], "DEN": [say(GOOD_DEN)]})
    extract.extract(
        extract.Request(out, CUTOFF, program=fake.program, limits=Limits(parallel=1), week_1=WEEK_1)
    )
    _, saved = audit_run.make_plan(request(out, fake, off=("camp_report",)))
    (case,) = saved["recall"]
    assert sorted(c["class"] for c in case["already_recorded"]) == ["camp_report", "injury"]


def test_an_injury_of_unknown_length_is_planted_as_season_ending(out: Path) -> None:
    unknown = replace(event(1), detail="length_unknown")
    changed = audit._wrong_detail(unknown, data(out), rng())
    assert changed is not None
    assert changed.detail == "out_for_season"
