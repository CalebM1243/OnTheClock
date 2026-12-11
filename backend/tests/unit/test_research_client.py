from __future__ import annotations

import json
from typing import Any

import pytest

from ontheclock.research.client import (
    ModelCallError,
    ModelReply,
    ReplyError,
    parse_finding,
    shorten,
)
from ontheclock.research.costs import Usage
from ontheclock.research.plan import CriterionSpec
from tests.research_helpers import TODAY, finding_reply, links, settings

CONFIG = settings()
USAGE = CONFIG.spec("usage_role")
INJURY = CONFIG.spec("injury_risk")
SOURCES = links("sleeper:1")
NOTHING = Usage()


def parse(text: str, spec: CriterionSpec = USAGE, *, complete: bool = True) -> Any:
    return parse_finding(
        ModelReply(text, NOTHING, complete=complete),
        subject="sleeper:1",
        spec=spec,
        as_of=TODAY,
        sources=SOURCES,
    )


def test_a_good_reply_becomes_a_finding_about_the_steps_player() -> None:
    parsed = parse(finding_reply(USAGE, SOURCES[:1], summary="Targets go up."))
    finding = parsed.finding
    assert (finding.player_id, finding.criterion, finding.as_of) == (
        "sleeper:1",
        "usage_role",
        TODAY,
    )
    assert (finding.points_pct, finding.spread_pct, finding.confidence) == (0.05, 0.04, 0.8)
    assert (finding.games_expected, finding.upside_pct) == (None, None)
    assert finding.summary == "Targets go up."
    assert finding.evidence == SOURCES[:1]
    assert (parsed.evidence_dropped, parsed.effects_dropped) == (0, ())


def test_the_model_does_not_choose_who_or_what_the_finding_is_about() -> None:
    text = finding_reply(
        USAGE, SOURCES, player_id="sleeper:999", criterion="injury_risk", as_of="1999-01-01"
    )
    finding = parse(text).finding
    assert (finding.player_id, finding.criterion, finding.as_of) == (
        "sleeper:1",
        "usage_role",
        TODAY,
    )


def test_links_that_are_not_in_the_source_pack_are_removed_and_counted() -> None:
    cited = [
        SOURCES[1],
        "https://elsewhere.example/made-up",
        SOURCES[1],
        "not a link",
        7,
        f" {SOURCES[0]} ",
    ]
    parsed = parse(finding_reply(USAGE, cited))
    assert parsed.finding.evidence == (SOURCES[1], SOURCES[0])
    assert parsed.evidence_dropped == 3


def test_a_finding_that_moves_the_player_must_cite_the_pack() -> None:
    with pytest.raises(ReplyError, match="cites nothing"):
        parse(finding_reply(USAGE, ["https://elsewhere.example/made-up"]))
    with pytest.raises(ReplyError, match="cites nothing"):
        parse(finding_reply(USAGE, []))
    nothing_to_say = json.dumps({"confidence": 0.6, "summary": "Nothing changes."})
    finding = parse(nothing_to_say).finding
    assert not finding.moves_anything
    assert finding.evidence == ()
    no_confidence = finding_reply(USAGE, [], confidence=0.0)
    assert not parse(no_confidence).finding.moves_anything


def test_effects_the_criterion_may_not_move_are_dropped_and_named() -> None:
    text = finding_reply(INJURY, SOURCES[:1], points_pct=-0.3, upside_pct=0.5)
    parsed = parse(text, INJURY)
    assert parsed.effects_dropped == ("points_pct", "upside_pct")
    assert (parsed.finding.points_pct, parsed.finding.upside_pct) == (None, None)
    assert (parsed.finding.games_expected, parsed.finding.spread_pct) == (15.0, 0.04)
    explicit_nulls = finding_reply(INJURY, SOURCES[:1], points_pct=None)
    assert parse(explicit_nulls, INJURY).effects_dropped == ()


def test_a_dropped_effect_does_not_count_as_moving_the_player() -> None:
    upside = CONFIG.spec("upside_contingency")
    text = json.dumps({"confidence": 0.9, "points_pct": 0.2, "evidence": []})
    parsed = parse(text, upside)
    assert parsed.effects_dropped == ("points_pct",)
    assert not parsed.finding.moves_anything


@pytest.mark.parametrize(
    ("text", "limit", "cut"),
    [
        ("Short enough.", 40, "Short enough."),
        # A sentence ends in the second half of what fits: stop there.
        ("He starts every game. The rest ran too long to keep", 40, "He starts every game."),
        ("Is he hurt? Nobody at the team would say so", 20, "Is he hurt?"),
        # None does: stop at a word, and say that more was said.
        (
            "No. A summary whose first full stop comes early",
            40,
            "No. A summary whose first full stop...",
        ),
        ("one two three four five six seven eight", 20, "one two three..."),
        ("a clause, cut after its comma, goes on", 13, "a clause..."),
        ("x" * 50, 20, "x" * 17 + "..."),
        # One very long last word does not cost everything before it.
        ("x. " + "y" * 50, 20, "x. " + "y" * 14 + "..."),
        # A sentence can end inside a quote or a bracket, at a line break, or
        # exactly where the room ends.
        ('He said "I am fine." The team said less than that', 30, 'He said "I am fine."'),
        ("He is out (ankle.) Nobody knows for how long yet", 30, "He is out (ankle.)"),
        ("He starts every game.\nThe rest ran too long to keep", 40, "He starts every game."),
        ("He starts now. More follows here", 14, "He starts now."),
        # No room for the dots: what fits, and never more.
        ("abcdef", 3, "abc"),
        ("abcdef", 0, ""),
    ],
)
def test_a_summary_too_long_ends_at_a_sentence_or_a_word(text: str, limit: int, cut: str) -> None:
    # The pilot's one cut summary ended "double-counting what con".
    assert shorten(text, limit) == cut
    assert len(shorten(text, limit)) <= limit


def test_a_summary_cannot_carry_characters_a_terminal_acts_on() -> None:
    # A page can hold an escape sequence and a model can copy it into its summary,
    # which `research checks` prints.
    links = ["https://example.com/sleeper-1/1"]
    copied = "Made up.\x1b]0;a title\x07 Next\x1b[2Jline.\nSecond\x00line\x9b.\r"
    reply = ModelReply(finding_reply(USAGE, links, summary=copied), NOTHING)
    parsed = parse_finding(reply, subject="sleeper:1", spec=USAGE, as_of=TODAY, sources=links)
    assert parsed.finding.summary == "Made up. ]0;a title  Next [2Jline.\nSecond line ."


def test_a_long_summary_is_cut_and_many_links_are_capped() -> None:
    many = [f"https://example.com/sleeper-1/{n}" for n in range(30)]
    reply = ModelReply(finding_reply(USAGE, many, summary="  " + "x" * 900), NOTHING)
    parsed = parse_finding(reply, subject="sleeper:1", spec=USAGE, as_of=TODAY, sources=many)
    assert len(parsed.finding.summary) == 600
    assert len(parsed.finding.evidence) == 20
    assert parsed.evidence_dropped == 0


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Here is the finding: {}", "not JSON"),
        ("", "not JSON"),
        ("[1, 2]", "not a JSON object"),
        ('"text"', "not a JSON object"),
        (json.dumps({"confidence": 0.5, "grade": 91}), "fields a finding does not: grade"),
        (json.dumps({"summary": "no confidence"}), r"not a valid finding \(confidence\)"),
        (json.dumps({"confidence": 1.5}), r"not a valid finding \(confidence\)"),
        (json.dumps({"confidence": "high"}), r"not a valid finding \(confidence\)"),
        (json.dumps({"confidence": 0.5, "points_pct": 3.0}), r"not a valid finding \(points_pct\)"),
        (
            json.dumps({"confidence": 0.5, "spread_pct": -0.1}),
            r"not a valid finding \(spread_pct\)",
        ),
        (json.dumps({"confidence": 0.5, "summary": 5}), r"not a valid finding \(summary\)"),
        (json.dumps({"confidence": 0.5, "evidence": "https://example.com"}), "list of links"),
        (json.dumps({"confidence": 0.5, "evidence": ["x"] * 201}), "list of links"),
        ("x" * 400_001, "too long"),
    ],
)
def test_a_reply_that_is_not_a_finding_is_refused(text: str, message: str) -> None:
    with pytest.raises(ReplyError, match=message):
        parse(text)


def test_numbers_json_allows_but_a_finding_does_not_are_refused() -> None:
    for value in ("NaN", "Infinity", "-Infinity"):
        with pytest.raises(ReplyError, match="not a valid finding"):
            parse(f'{{"confidence": 0.5, "points_pct": {value}}}')
        with pytest.raises(ReplyError, match="not a valid finding"):
            parse(f'{{"confidence": {value}}}')


def test_a_reply_that_was_cut_short_is_refused() -> None:
    with pytest.raises(ReplyError, match="cut short"):
        parse(finding_reply(USAGE, SOURCES), complete=False)


def test_a_failed_call_says_what_it_used_if_it_knows() -> None:
    assert ModelCallError("down").usage is None
    assert ModelCallError("down").retry
    error = ModelCallError("refused", usage=Usage(10, 0), retry=False)
    assert (str(error), error.usage, error.retry) == ("refused", Usage(10, 0), False)


def test_a_reply_nested_too_deep_to_parse_is_just_not_json() -> None:
    # Far under the length limit, and enough to overflow the JSON parser's stack.
    deep = "[" * 100_000
    with pytest.raises(RecursionError):
        json.loads(deep)
    with pytest.raises(ReplyError, match="not JSON"):
        parse(deep)
    with pytest.raises(ReplyError, match="not JSON"):
        parse('{"confidence": ' + "[" * 100_000)
