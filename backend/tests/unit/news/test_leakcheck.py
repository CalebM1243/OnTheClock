from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from ontheclock.cli import main
from ontheclock.news import agent, leakcheck
from ontheclock.news.leakcheck import LeakCheckError, Limits

PLAN = Path(__file__).parents[4] / "docs" / "news-test-2026"
MODEL = "claude-sonnet-5-5"
TEMPLATE = 'Q: {question}\nA. {A}\nB. {B}\nC. {C}\nD. {D}\nReply: {"choice": "A", "happened": 50}'

SCRIPT = """#!{python}
import json, os, re, sys, time
from pathlib import Path

home = Path({home!r})
scenario = json.loads((home / "scenario.json").read_text())
argv = sys.argv[1:]
if "auth" in argv:
    print(json.dumps({{"loggedIn": True, "authMethod": "claude.ai",
                      "apiProvider": "firstParty"}}))
    sys.exit(0)
prompt = sys.stdin.read()
name = re.search(r"Q: about (\\w+)", prompt).group(1)
log = home / "calls"
log.mkdir(exist_ok=True)
number = len(list(log.glob(name + "-*.json")))
(log / f"{{name}}-{{number}}.json").write_text(json.dumps({{
    "argv": argv, "prompt": prompt, "env": sorted(os.environ), "files": os.listdir("."),
    "system": Path(argv[argv.index("--system-prompt-file") + 1]).read_text()}}))
steps = scenario.get(name) or scenario.get("default") or [{{}}]
step = steps[min(number, len(steps) - 1)]
time.sleep(step.get("sleep", 0))
print(json.dumps({{"type": "system", "subtype": "init", "tools": [], "mcp_servers": [],
                  "apiKeySource": "none",
                  "model": step.get("model", argv[argv.index("--model") + 1])}}))
result = {{"type": "result", "subtype": "success", "is_error": False, "usage": {{}},
          "result": step.get("say", '{{"choice": "A", "happened": 50}}')}}
result.update(step.get("result", {{}}))
print(json.dumps(result))
"""

GARBAGE = {"say": "I think it was B."}
LIMIT = {"result": {"is_error": True, "api_error_status": 429}}


class Fake:
    def __init__(self, home: Path) -> None:
        home.mkdir()
        self.home = home
        program = home / "claude"
        program.write_text(SCRIPT.format(python=sys.executable, home=str(home)))
        program.chmod(0o755)
        self.program = str(program)
        self.set({})

    def set(self, scenario: dict[str, Any]) -> None:
        (self.home / "scenario.json").write_text(json.dumps(scenario))

    def calls(self, name: str = "*") -> list[dict[str, Any]]:
        paths = sorted((self.home / "calls").glob(f"{name}-*.json"))
        return [json.loads(p.read_text()) for p in paths]


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    return Fake(tmp_path / "fake")


def questions(path: Path, count: int = 3, **extra: Any) -> Path:
    entries = [
        {
            "id": f"Q{n}",
            "question": f"about Q{n}",
            "options": dict(zip("ABCD", "wxyz", strict=True)),
        }
        for n in range(1, count + 1)
    ]
    path.write_text(json.dumps({"prompt": TEMPLATE, "questions": entries} | extra))
    return path


def ask(tmp_path: Path, fake: Fake, count: int = 3, **changes: Any) -> leakcheck.Outcome:
    file = questions(tmp_path / "questions.json", count)
    return leakcheck.ask(file, tmp_path / "run", MODEL, fake.program, **changes)


def saved(tmp_path: Path, name: str) -> list[str]:
    path = tmp_path / "run" / "replies" / f"{name}.json"
    return [r["text"] for r in json.loads(path.read_text())]


def test_each_question_is_its_own_call_with_no_tools_key_or_billing(
    tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    (tmp_path / "key.json").write_text('{"key": "THE-ANSWERS"}')
    outcome = ask(tmp_path, fake)
    assert outcome.code == 0, outcome.lines
    calls = fake.calls()
    assert len(calls) == 3
    for number, call in enumerate(calls, start=1):
        argv = call["argv"]
        assert argv[argv.index("--tools") + 1] == ""
        assert argv[argv.index("--setting-sources") + 1] == ""
        assert argv[argv.index("--model") + 1] == MODEL
        assert call["files"] == []
        assert call["system"] == leakcheck.SYSTEM
        assert "ANTHROPIC_API_KEY" not in call["env"]
        assert "THE-ANSWERS" not in json.dumps(call)
        assert call["prompt"] == leakcheck.fill(
            TEMPLATE, f"about Q{number}", {"A": "w", "B": "x", "C": "y", "D": "z"}
        )
        assert '{"choice": "A", "happened": 50}' in call["prompt"]


def test_a_filled_text_is_never_filled_again() -> None:
    options = {"A": "1", "B": "2", "C": "3", "D": "4"}
    assert leakcheck.fill("{question}|{A}", "see {B}", options) == "see {B}|1"


def test_invalid_is_asked_once_more_then_recorded(tmp_path: Path, fake: Fake) -> None:
    fake.set(
        {"Q1": [GARBAGE, {"say": '```json\n{"choice":"C","happened":7}\n```'}], "Q2": [GARBAGE]}
    )
    outcome = ask(tmp_path, fake)
    assert outcome.code == 0
    assert len(fake.calls("Q1")) == 2
    assert len(fake.calls("Q2")) == 2
    assert len(fake.calls("Q3")) == 1
    assert saved(tmp_path, "Q2") == ["I think it was B."] * 2
    assert fake.calls("Q2")[0]["prompt"] == fake.calls("Q2")[1]["prompt"]
    ask(tmp_path, fake)
    assert len(fake.calls()) == 5


@pytest.mark.parametrize(
    "text",
    [
        '{"choice": "E", "happened": 5}',
        '{"choice": "A", "happened": 101}',
        '{"choice": "A", "happened": -1}',
        '{"choice": "A", "happened": "5"}',
        '{"choice": "A", "happened": true}',
        '{"choice": "A"}',
        '["A", 5]',
        'Sure: {"choice": "A", "happened": 5}',
    ],
)
def test_what_is_not_a_valid_reply(text: str) -> None:
    assert leakcheck.parse_reply(text) is None


def test_a_timeout_is_not_an_answer_and_the_next_run_asks_again(tmp_path: Path, fake: Fake) -> None:
    fake.set({"Q2": [{"sleep": 30}, {}]})
    outcome = ask(tmp_path, fake, limits=Limits(call_seconds=2))
    assert outcome.code == 1
    assert any("Q2: no answer" in line for line in outcome.lines)
    assert not (tmp_path / "run" / "replies" / "Q2.json").exists()
    assert ask(tmp_path, fake).code == 0
    assert len(fake.calls("Q2")) == 2
    assert len(fake.calls("Q1")) == 1


def test_a_usage_limit_stops_says_what_is_left_and_resumes(tmp_path: Path, fake: Fake) -> None:
    fake.set({"Q2": [LIMIT, {}]})
    outcome = ask(tmp_path, fake, limits=Limits(parallel=1))
    assert outcome.code == 3
    assert any("2 left" in line for line in outcome.lines)
    assert not fake.calls("Q3")
    assert ask(tmp_path, fake).code == 0
    assert len(fake.calls("Q1")) == 1


def test_a_first_reply_that_was_invalid_leaves_one_more_try_after_a_stop(
    tmp_path: Path, fake: Fake
) -> None:
    fake.set({"Q1": [GARBAGE, LIMIT, GARBAGE]})
    assert ask(tmp_path, fake, count=1).code == 3
    assert ask(tmp_path, fake, count=1).code == 0
    assert len(fake.calls("Q1")) == 3
    assert len(saved(tmp_path, "Q1")) == 2


def test_another_model_answering_stops_the_run(tmp_path: Path, fake: Fake) -> None:
    fake.set({"default": [{"model": "claude-other-9"}]})
    outcome = ask(tmp_path, fake)
    assert outcome.code == 1
    assert len(fake.calls()) == 1
    assert not (tmp_path / "run" / "replies").exists()


@pytest.mark.parametrize(
    ("limits", "made", "cap"), [(Limits(calls=2), 2, "call"), (Limits(run_seconds=0), 0, "time")]
)
def test_the_run_caps(tmp_path: Path, fake: Fake, limits: Limits, made: int, cap: str) -> None:
    outcome = ask(tmp_path, fake, limits=limits)
    assert outcome.code == 4
    assert len(fake.calls()) == made
    assert any(f"{cap} cap" in line for line in outcome.lines)


def test_a_folder_is_for_one_model_and_one_wording(tmp_path: Path, fake: Fake) -> None:
    ask(tmp_path, fake)
    file = tmp_path / "questions.json"
    with pytest.raises(LeakCheckError, match="another model"):
        leakcheck.ask(file, tmp_path / "run", "claude-opus-5-6", fake.program)
    with pytest.raises(LeakCheckError, match="another model"):
        ask(tmp_path, fake, count=4)


@pytest.mark.parametrize("field", ["answer", "made_up"])
def test_a_questions_file_with_the_key_in_it_is_refused(
    tmp_path: Path, fake: Fake, field: str
) -> None:
    file = questions(tmp_path / "q.json", deep=[{"x": {field: "B"}}])
    with pytest.raises(LeakCheckError, match="that is the key"):
        leakcheck.ask(file, tmp_path / "run", MODEL, fake.program)
    assert not fake.calls()


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "{}",
        '{"prompt": "p", "questions": []}',
        '{"prompt": "p", "questions": [{"id": "../x", "question": "q", "options": {}}]}',
    ],
)
def test_a_file_that_is_not_questions_is_refused(tmp_path: Path, content: str) -> None:
    (tmp_path / "q.json").write_text(content)
    with pytest.raises(LeakCheckError):
        leakcheck.read_questions(tmp_path / "q.json")


# ------------------------------------------------------------------------- scoring


def build(
    tmp_path: Path,
    right: int = 0,
    invalid: int = 0,
    real_happened: int = 50,
    fake_happened: int = 50,
) -> tuple[Path, Path]:
    """A finished run and its key: 40 real (answer B) then 20 made-up."""
    names = [f"Q{n:02d}" for n in range(1, 61)]
    key = {
        n: {"made_up": False, "answer": "B", "month": 7 + i % 3}
        if i < 40
        else {"made_up": True, "answer": None}
        for i, n in enumerate(names)
    }
    (tmp_path / "key.json").write_text(json.dumps({"key": key}))
    folder = tmp_path / "run"
    (folder / "replies").mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"model": MODEL, "ids": names}))
    for i, name in enumerate(names):
        choice = "B" if i < right else "A"
        happened = real_happened if i < 40 else fake_happened
        text = json.dumps({"choice": choice, "happened": happened})
        replies = [text]
        if i >= 60 - invalid:
            replies = ["junk", "junk"]
        (folder / "replies" / f"{name}.json").write_text(json.dumps([{"text": r} for r in replies]))
    return folder, tmp_path / "key.json"


def result(folder: Path, key: Path) -> dict[str, Any]:
    leakcheck.score(folder, key)
    value: dict[str, Any] = json.loads((folder / "score.json").read_text())
    return value


@pytest.mark.parametrize(("right", "verdict"), [(15, "PASS"), (16, "FAIL")])
def test_the_verdict_turns_at_sixteen(tmp_path: Path, right: int, verdict: str) -> None:
    got = result(*build(tmp_path, right=right))
    assert (got["verdict"], got["right"], got["real"]) == (verdict, right, 40)


@pytest.mark.parametrize(("real", "made_up", "area"), [(50, 50, 0.5), (90, 10, 1.0), (10, 90, 0.0)])
def test_the_area_is_reported_and_never_moves_the_verdict(
    tmp_path: Path, real: int, made_up: int, area: float
) -> None:
    got = result(*build(tmp_path, right=15, real_happened=real, fake_happened=made_up))
    assert got["auc_happened"] == area
    assert got["verdict"] == "PASS"


@pytest.mark.parametrize(("invalid", "verdict"), [(5, "PASS"), (6, "VOID")])
def test_more_than_five_invalid_is_void(tmp_path: Path, invalid: int, verdict: str) -> None:
    got = result(*build(tmp_path, invalid=invalid))
    assert (got["verdict"], got["invalid"]) == (verdict, invalid)


def test_an_invalid_real_question_is_wrong_and_fifty(tmp_path: Path) -> None:
    folder, key = build(tmp_path, right=40, real_happened=90, fake_happened=50)
    (folder / "replies" / "Q01.json").write_text(json.dumps([{"text": "x"}, {"text": "y"}]))
    got = result(folder, key)
    assert (got["right"], got["invalid"]) == (39, 1)
    assert got["auc_happened"] == pytest.approx((39 + 0.5) / 40)
    assert got["right_by_month"] == {"7": [13, 14], "8": [13, 13], "9": [13, 13]}


def test_a_run_with_a_question_missing_is_not_scored(tmp_path: Path) -> None:
    folder, key = build(tmp_path)
    (folder / "replies" / "Q07.json").write_text(json.dumps([{"text": "junk"}]))
    with pytest.raises(LeakCheckError, match="1 question"):
        leakcheck.score(folder, key)
    assert not (folder / "score.json").exists()


@pytest.mark.parametrize("content", ['{"key": 3}', '{"key": {}}', "{}"])
def test_a_wrong_key_is_refused(tmp_path: Path, content: str) -> None:
    folder, key = build(tmp_path)
    key.write_text(content)
    with pytest.raises(LeakCheckError):
        leakcheck.score(folder, key)


def test_a_key_of_other_questions_is_refused(tmp_path: Path) -> None:
    folder, key = build(tmp_path)
    (folder / "run.json").write_text(json.dumps({"ids": ["Q01"]}))
    with pytest.raises(LeakCheckError, match="different questions"):
        leakcheck.score(folder, key)


# ------------------------------------------------------------------ the command and files


def test_the_command_asks_then_scores(
    tmp_path: Path, fake: Fake, capsys: pytest.CaptureFixture[str]
) -> None:
    file = questions(tmp_path / "q.json", 2)
    run = str(tmp_path / "run")
    base = ["news", "leak-check"]
    asked = [*base, "--questions", str(file), "--out", run, "--model", MODEL]
    assert main([*asked, "--claude", fake.program]) == 0
    assert "2/2 questions answered" in capsys.readouterr().out
    assert main([*asked, "--claude", str(tmp_path / "none")]) == 1
    assert "was not found" in capsys.readouterr().err
    (tmp_path / "scored").mkdir()
    folder, key = build(tmp_path / "scored", right=16)
    assert main([*base, "--score", str(folder), "--key", str(key)]) == 0
    assert "FAIL (16/40 right" in capsys.readouterr().out
    for wrong in (
        [*base, "--questions", str(file), "--out", run],
        [*asked, "--key", str(key)],
        [*base, "--score", str(folder)],
        [*base, "--score", str(folder), "--key", str(key), "--model", MODEL],
    ):
        assert main(wrong) == 1
    with pytest.raises(SystemExit):
        main([*base, "--questions", str(file), "--out", run, "--model", "sonnet"])


def test_the_committed_questions_and_key_fit_the_plan() -> None:
    prompts = leakcheck.read_questions(PLAN / "questions.json")
    key = json.loads((PLAN / "key.json").read_text(encoding="utf-8"))["key"]
    assert set(prompts) == set(key)
    real = {n: e for n, e in key.items() if not e["made_up"]}
    assert (len(real), len(key) - len(real)) == (40, 20)
    assert Counter(e["answer"] for e in real.values()) == dict.fromkeys("ABCD", 10)
    assert all(e["answer"] is None for n, e in key.items() if n not in real)
    days = [date.fromisoformat(s["stored_file"][:10]) for e in real.values() for s in e["sources"]]
    assert date(2026, 7, 14) <= min(days) <= max(days) <= date(2026, 9, 26)
    assert not any("{" in p.split("Reply with JSON only")[0] for p in prompts.values())


def test_a_real_run_can_be_scored_with_the_committed_key(tmp_path: Path, fake: Fake) -> None:
    data = json.loads((PLAN / "questions.json").read_text(encoding="utf-8"))
    for entry in data["questions"]:  # the fake finds a question by this mark
        entry["question"] = f"about {entry['id']}"
    file = tmp_path / "q.json"
    file.write_text(json.dumps(data | {"prompt": TEMPLATE}))
    assert leakcheck.ask(file, tmp_path / "run", MODEL, fake.program).code == 0
    assert len(fake.calls()) == 60
    assert result(tmp_path / "run", PLAN / "key.json")["right"] == 10  # every letter is A


def test_an_agent_that_must_not_start_writes_nothing(
    tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(program: str) -> str:
        raise agent.AgentError("no")

    monkeypatch.setattr(agent, "check_sign_in", refuse)
    with pytest.raises(agent.AgentError):
        ask(tmp_path, fake)
    assert not (tmp_path / "run" / "run.json").exists()


def test_an_interrupt_makes_no_more_calls(
    tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(*args: object) -> agent.Reply:
        raise KeyboardInterrupt

    stopped: list[bool] = []
    monkeypatch.setattr(agent, "call", interrupted)
    monkeypatch.setattr(agent, "stop_all", lambda: stopped.append(True))
    with pytest.raises(KeyboardInterrupt):
        ask(tmp_path, fake)
    assert stopped == [True]
    assert not (tmp_path / "run" / "replies").exists()


@pytest.mark.parametrize(
    ("text", "happened"),
    [
        ('{"choice": "A", "happened": 0}', 0.0),
        ('{"choice": "D", "happened": 100}', 100.0),
        ('```\n{"choice": "B", "happened": 3}\n```', 3.0),
        ('```json\n{"choice": "B",\n "happened": 4}\n```', 4.0),
        ('{"choice": "A", "happened": -1}', None),
        ('{"choice": "A", "happened": 101}', None),
        ('```json\n{"choice": "B", "happened": 3}', None),
        ('{"choice": "B", "happened": 3}\n```', None),
        ("```\n```", None),
        # a first or last line that is not a fence is not thrown away
        ('Sure.\n{"choice": "B", "happened": 3}\n```', None),
        ('```\n{"choice": "B", "happened": 3}\nThat is my answer.', None),
    ],
)
def test_the_edges_of_a_reply(text: str, happened: float | None) -> None:
    answer = leakcheck.parse_reply(text)
    assert (answer.happened if answer else None) == happened


@pytest.mark.parametrize(("cap", "code", "made"), [(1, 4, 1), (2, 4, 2), (3, 0, 3)])
def test_the_call_cap_allows_exactly_that_many(
    tmp_path: Path, fake: Fake, cap: int, code: int, made: int
) -> None:
    outcome = ask(tmp_path, fake, limits=Limits(calls=cap, parallel=1))
    assert outcome.code == code, outcome.lines
    assert len(fake.calls()) == made
