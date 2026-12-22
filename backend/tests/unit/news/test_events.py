from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ontheclock.news.events import (
    CLASSES,
    Confidence,
    Event,
    EventClass,
    EventError,
    EvidenceIndex,
    Scope,
    check_evidence,
    known_by,
    parse_event,
    parse_events,
    usable,
)
from ontheclock.news.evidence import EvidenceStore

T0 = datetime(2027, 6, 1, 12, 0, tzinfo=UTC)
URL = "https://github.com/nflverse/nflverse-data/releases/download/trades/trades.csv"
BODY = "trade_id,season\n1,2027\nWR  Jordan Example  traded from KC to DEN\n"
QUOTE = "wr jordan example traded from kc to den"


def store_with(root: Path) -> EvidenceStore:
    store = EvidenceStore(root)
    store.append("nflverse.trades", URL, BODY.encode(), T0)
    store.append("nflverse.trades", URL, (BODY + "more\n").encode(), T0 + timedelta(days=30))
    return store


def raw(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "class": "injury",
        "player_id": "4881",
        "player_name": "Jordan Example",
        "detail": "out_long",
        "confidence": "high",
        "evidence": [{"seq": 1, "url": URL, "quote": QUOTE}],
    }
    return {k: v for k, v in (base | changes).items() if v is not None}


def test_a_good_event_is_read_and_round_trips() -> None:
    event = parse_event(raw())
    assert event.event_class is EventClass.INJURY
    assert (event.player_id, event.detail, event.confidence) == (
        "4881",
        "out_long",
        Confidence.HIGH,
    )
    assert event.scope is Scope.PLAYER
    assert event.key == "4881"
    assert parse_event(event.to_dict()) == event
    assert event.to_dict()["class"] == "injury"
    assert "team" not in event.to_dict()


def test_every_class_has_a_scope_and_a_closed_list_of_details() -> None:
    assert set(CLASSES) == set(EventClass)
    for event_class, (scope, details) in CLASSES.items():
        assert isinstance(scope, Scope)
        assert details is None or len(details) == len(set(details)) >= 2, event_class
    assert CLASSES[EventClass.QB_CHANGE][0] is Scope.TEAM
    assert CLASSES[EventClass.SUSPENSION][1] is None


def fields_for(event_class: EventClass, detail: str | None) -> dict[str, Any]:
    scope = CLASSES[event_class][0]
    fields = raw(**{"class": event_class.value, "detail": detail})
    if scope is Scope.TEAM:
        fields = raw(
            **{
                "class": event_class.value,
                "detail": detail,
                "player_id": None,
                "player_name": None,
                "team": "KC",
            }
        )
    elif event_class in (EventClass.DEPARTURE, EventClass.ARRIVAL):
        fields["team"] = "KC"
    if event_class is EventClass.SUSPENSION:
        fields["games"] = 6
    return fields


def test_each_class_accepts_each_of_its_details_and_nothing_else() -> None:
    for event_class, (_, details) in CLASSES.items():
        for detail in details or (None,):
            assert parse_event(fields_for(event_class, detail)).detail == detail
        if details:
            with pytest.raises(EventError, match="detail must be one of"):
                parse_event(fields_for(event_class, "other"))
            with pytest.raises(EventError, match="detail must be one of"):
                parse_event(fields_for(event_class, None))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"class": "trade_rumour"}, "closed lists"),
        ({"class": None}, "closed lists"),
        ({"class": 3}, "closed lists"),
        ({"confidence": "certain"}, "closed lists"),
        ({"confidence": 1}, "closed lists"),
        ({"surprise": 1}, "unknown field"),
        ({"player_id": None}, "player_id of digits"),
        ({"player_id": "abc"}, "player_id of digits"),
        ({"player_id": "1" * 13}, "1 to 12 characters|player_id"),
        ({"player_id": 4881}, "player_id"),
        ({"team": "XXX"}, "NFL team"),
        ({"detail": None}, "detail must be one of"),
        ({"detail": 3}, "detail"),
        ({"games": 3}, "only a suspension"),
        ({"player_name": ""}, "player_name"),
        ({"player_name": "x" * 81}, "player_name"),
        ({"evidence": []}, "1 to 5 pieces"),
        ({"evidence": "none"}, "1 to 5 pieces"),
        ({"evidence": [raw()["evidence"][0]] * 6}, "1 to 5 pieces"),
        ({"evidence": [{"seq": 1, "url": URL}]}, "exactly seq, url and quote"),
        ({"evidence": [{"seq": 1, "url": URL, "quote": QUOTE, "x": 1}]}, "exactly seq"),
        ({"evidence": [{"seq": "1", "url": URL, "quote": QUOTE}]}, "whole number"),
        ({"evidence": [{"seq": 0, "url": URL, "quote": QUOTE}]}, "whole number"),
        ({"evidence": [{"seq": True, "url": URL, "quote": QUOTE}]}, "whole number"),
        ({"evidence": [{"seq": 1, "url": "http://x.example/a", "quote": QUOTE}]}, "https"),
        ({"evidence": [{"seq": 1, "url": URL, "quote": "short"}]}, "at least 8"),
        ({"evidence": [{"seq": 1, "url": URL, "quote": "q" * 401}]}, "quote"),
        ({"evidence": [{"seq": 1, "url": "https://x/" + "a" * 500, "quote": QUOTE}]}, "url"),
    ],
)
def test_bad_events_are_refused_with_a_reason(changes: dict[str, Any], message: str) -> None:
    fields = raw(**changes)
    if changes.get("class") is None and "class" in changes:
        fields.pop("class", None)
    with pytest.raises(EventError, match=message):
        parse_event(fields)


def test_an_event_is_an_object() -> None:
    for bad in ("injury", 3, None, [], [raw()]):
        with pytest.raises(EventError, match="an event is an object"):
            parse_event(bad)


def test_team_events_take_a_team_not_a_player_and_player_events_a_player() -> None:
    team = parse_event(raw(**{"class": "qb_change", "detail": "new_starter", "team": "KC",
                              "player_id": None, "player_name": None}))  # fmt: skip
    assert (team.key, team.scope) == ("KC", Scope.TEAM)
    with pytest.raises(EventError, match="about a team"):
        parse_event(raw(**{"class": "qb_change", "detail": "new_starter", "team": "KC"}))
    with pytest.raises(EventError, match="about a team"):
        parse_event(raw(**{"class": "qb_change", "detail": "new_starter", "player_id": None}))
    with pytest.raises(EventError, match="needs the team"):
        parse_event(raw(**{"class": "arrival", "detail": "signed"}))
    with pytest.raises(EventError, match="needs the team"):
        parse_event(raw(**{"class": "departure", "detail": "released"}))


def test_a_suspension_has_games_from_1_to_17_and_no_detail() -> None:
    fields = raw(**{"class": "suspension", "detail": None, "games": 17})
    assert parse_event(fields).games == 17
    assert parse_event(raw(**{"class": "suspension", "detail": None, "games": 1})).games == 1
    for bad in (0, 18, -1, "6", 2.5, True, None):
        with pytest.raises(EventError, match="games"):
            parse_event(raw(**{"class": "suspension", "detail": None, "games": bad}))
    with pytest.raises(EventError, match="takes no detail"):
        parse_event(raw(**{"class": "suspension", "detail": "out_long", "games": 4}))


def test_parse_events_keeps_the_good_lists_the_bad_and_drops_repeats() -> None:
    text = json.dumps([raw(), {"class": "nope"}, raw(), raw(detail="out_short"), 5])
    events, rejected = parse_events(text)
    assert [e.detail for e in events] == ["out_long", "out_short"]
    assert [r.index for r in rejected] == [1, 4]
    assert "closed lists" in rejected[0].reason
    for bad in ("not json", "{}", '"x"', "null"):
        with pytest.raises(EventError):
            parse_events(bad)
    assert parse_events("[]") == ([], [])


def test_the_id_is_the_claim_and_its_evidence_not_the_wording_of_the_name() -> None:
    base = parse_event(raw())
    assert parse_event(raw(player_name="J. Example")).id == base.id
    assert parse_event(raw(confidence="low")).id == base.id
    assert parse_event(raw(detail="out_short")).id != base.id
    assert parse_event(raw(player_id="4882")).id != base.id
    other = [{"seq": 2, "url": URL, "quote": QUOTE}]
    assert parse_event(raw(evidence=other)).id != base.id
    assert len(base.id) == 16


# ----------------------------------------------------------- against the evidence log


def test_the_cited_line_url_and_quote_are_checked_against_the_log(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    assert check_evidence(parse_event(raw()), EvidenceIndex(store)) == []
    wrong_seq = parse_event(raw(evidence=[{"seq": 9, "url": URL, "quote": QUOTE}]))
    assert check_evidence(wrong_seq, EvidenceIndex(store)) == ["seq 9: no such line in the log"]
    other_url = "https://example.org/other"
    wrong_url = parse_event(raw(evidence=[{"seq": 1, "url": other_url, "quote": QUOTE}]))
    assert check_evidence(wrong_url, EvidenceIndex(store)) == [
        f"seq 1: the url is not the line's ({URL})"
    ]
    invented = parse_event(raw(evidence=[{"seq": 1, "url": URL, "quote": "he will miss the year"}]))
    assert check_evidence(invented, EvidenceIndex(store)) == [
        "seq 1: the quote is not in the stored body"
    ]


def test_a_quote_matches_across_spacing_and_case_but_not_across_words(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    for quote in (
        "WR Jordan Example\ttraded from KC",
        "wr jordan example traded",
        "Example traded",
    ):
        event = parse_event(raw(evidence=[{"seq": 1, "url": URL, "quote": quote}]))
        assert check_evidence(event, EvidenceIndex(store)) == [], quote
    event = parse_event(raw(evidence=[{"seq": 1, "url": URL, "quote": "example traded to den"}]))
    assert check_evidence(event, EvidenceIndex(store))


def test_every_cited_line_is_checked(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    good = {"seq": 1, "url": URL, "quote": QUOTE}
    bad = {"seq": 2, "url": URL, "quote": "text that is not there"}
    problems = check_evidence(parse_event(raw(evidence=[good, bad])), EvidenceIndex(store))
    assert problems == ["seq 2: the quote is not in the stored body"]


def test_a_body_that_is_missing_from_the_store_fails_the_quote(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    for path in (tmp_path / "raw").rglob("*.gz"):
        path.unlink()
    assert check_evidence(parse_event(raw()), EvidenceIndex(store)) == [
        "seq 1: the quote is not in the stored body"
    ]


def test_an_event_is_known_when_its_last_evidence_was_fetched(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    event = parse_event(raw(evidence=[
        {"seq": 1, "url": URL, "quote": QUOTE}, {"seq": 2, "url": URL, "quote": QUOTE},
    ]))  # fmt: skip
    assert known_by(event, EvidenceIndex(store)) == T0 + timedelta(days=30)
    assert known_by(parse_event(raw()), EvidenceIndex(store)) == T0
    missing = parse_event(raw(evidence=[{"seq": 9, "url": URL, "quote": QUOTE}]))
    assert known_by(missing, EvidenceIndex(store)) is None


def test_only_events_whose_evidence_was_in_the_log_by_the_cutoff_are_usable(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    early = parse_event(raw())
    late = parse_event(raw(evidence=[{"seq": 2, "url": URL, "quote": QUOTE}], detail="out_short"))
    unknown = parse_event(
        raw(evidence=[{"seq": 9, "url": URL, "quote": QUOTE}], detail="back_by_week_1")
    )
    events: list[Event] = [early, late, unknown]
    assert usable(events, store, T0) == [early]  # exactly at the fetch time counts
    assert usable(events, store, T0 - timedelta(seconds=1)) == []
    assert usable(events, store, T0 + timedelta(days=30)) == [early, late]
    with pytest.raises(ValueError, match="time zone"):
        usable(events, store, datetime(2027, 8, 1))  # noqa: DTZ001


def test_a_repeated_claim_keeps_the_first_report_of_it() -> None:
    first = raw(confidence="high", player_name="First Name")
    again = raw(confidence="low", player_name="Second Name")
    events, rejected = parse_events(json.dumps([first, again]))
    assert rejected == []
    assert [(e.confidence, e.player_name) for e in events] == [(Confidence.HIGH, "First Name")]


def test_usable_drops_events_whose_evidence_does_not_check_out(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    good = parse_event(raw())
    fabricated = parse_event(
        raw(evidence=[{"seq": 1, "url": URL, "quote": "he tore his acl in practice today"}])
    )
    wrong_url = parse_event(
        raw(evidence=[{"seq": 1, "url": "https://example.org/x", "quote": QUOTE}])
    )
    missing = parse_event(raw(evidence=[{"seq": 9, "url": URL, "quote": QUOTE}]))
    assert usable([fabricated, wrong_url, missing, good], store, T0 + timedelta(days=60)) == [good]


def test_a_quote_must_be_about_the_player_or_team_the_event_names(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    generic = {"seq": 1, "url": URL, "quote": "season 1,2027"}
    other = parse_event(raw(player_name="Someone Else", evidence=[generic]))
    assert check_evidence(other, EvidenceIndex(store)) == [
        "seq 1: the stored body never mentions 'else'"
    ]
    suffix = parse_event(raw(player_name="Jordan Example Jr.", evidence=[generic]))
    assert check_evidence(suffix, EvidenceIndex(store)) == []  # surname is 'example'
    assert check_evidence(parse_event(raw_team("DEN")), EvidenceIndex(store)) == []
    assert check_evidence(parse_event(raw_team("CHI")), EvidenceIndex(store)) == [
        "seq 1: the stored body never mentions 'chi'"
    ]


def raw_team(team: str) -> dict[str, Any]:
    return {
        "class": "coaching_change",
        "team": team,
        "detail": "head_coach",
        "confidence": "high",
        "evidence": [{"seq": 1, "url": URL, "quote": "kc to den"}],
    }


def test_two_reports_of_one_quote_with_different_urls_keep_the_first(tmp_path: Path) -> None:
    store = store_with(tmp_path)
    first = raw()
    second = raw(evidence=[{"seq": 1, "url": "https://example.org/x", "quote": QUOTE}])
    events, rejected = parse_events(json.dumps([first, second]))
    assert rejected == []
    assert len(events) == 1
    assert check_evidence(events[0], EvidenceIndex(store)) == []


@pytest.mark.parametrize("name", [None, "", "  ", "J.", "Jr."])
def test_a_player_event_needs_a_name_with_a_surname(name: str | None) -> None:
    with pytest.raises(EventError, match="player_name"):
        parse_event(raw(player_name=name))
    team_event = parse_event(raw_team("DEN"))  # team events need no name
    assert team_event.player_name is None
