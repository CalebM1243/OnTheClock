"""The replays' latency table for CI's step summary (``replay_helpers.latency_table``)."""

from __future__ import annotations

from pathlib import Path

from tests.replay_helpers import (
    FIRST_ADVICE_SECONDS,
    FRESH_ADVICE_SECONDS,
    Turn,
    latency_table,
    write_latency_table,
)

TURNS = [
    Turn(3, 0.74, 1.2, "sleeper:9221", "RB"),
    Turn(18, 1.31, 1.31, "sleeper:6794", "WR"),
    Turn(23, 0.5, 1.67, "sleeper:4881", "QB"),
]


def test_the_table_leads_with_the_outcome_and_the_slowest_turn() -> None:
    text = latency_table("test_replay[slot3]", TURNS, "passed")
    lines = text.splitlines()
    assert lines[0] == "### test_replay[slot3]: passed"
    budgets = f"Budgets: {FIRST_ADVICE_SECONDS:g} s and {FRESH_ADVICE_SECONDS:g} s."
    assert lines[2] == (
        "3 turns. Slowest advice 1.31 s (pick 18), on its own odds 1.67 s (pick 23). " + budgets
    )
    rows = [line for line in lines if line.startswith("| ") and line[2].isdigit()]
    assert rows == [
        "| 3 | RB | 0.74 | 1.20 |",
        "| 18 | WR | 1.31 | 1.31 |",
        "| 23 | QB | 0.50 | 1.67 |",
    ]
    # The rows fold away; the outcome and the slowest turn stay in the open.
    assert text.index("<details>") > text.index("Slowest")
    assert "</details>" in text
    assert text.endswith("\n\n")  # the next table starts on its own


def test_a_replay_that_stopped_before_its_first_turn_says_so() -> None:
    text = latency_table("test_replay", [], "failed (the channel said error)")
    assert text.startswith("### test_replay: failed (the channel said error)\n")
    assert "No turn completed." in text
    assert "<details>" not in text


def test_a_failure_message_cannot_break_the_table_or_add_html() -> None:
    message = "failed (AssertionError: a | b\n<script>x</script>" + "y" * 300 + ")"
    heading, after = latency_table("t", TURNS, message).splitlines()[:2]
    assert not {"|", "<", ">"} & set(heading)
    assert after == ""  # the message's line break did not end the heading early
    assert len(heading) <= len("### t: ") + 200
    assert heading.endswith("…")


def test_tables_are_appended_one_after_another(tmp_path: Path) -> None:
    summary = tmp_path / "summary.md"
    summary.write_text("earlier step\n", encoding="utf-8")
    write_latency_table(summary, "first", TURNS, "passed")
    write_latency_table(summary, "second", [], "failed")
    text = summary.read_text(encoding="utf-8")
    assert text.startswith("earlier step\n### first: passed\n")
    assert text.index("### first") < text.index("### second: failed")
