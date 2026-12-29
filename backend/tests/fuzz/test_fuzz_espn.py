"""Property tests: whatever the ESPN draft room sends (or a client claims it sent), the
line reader, the INIT decoder and the board tracker never raise, and the board they
build always applies cleanly to the draft engine."""

from __future__ import annotations

import base64
from datetime import UTC, datetime

import pytest
from hypothesis import event, given, settings
from hypothesis import strategies as st

from ontheclock.adapters.espn.board import PickTracker
from ontheclock.adapters.espn.frames import (
    decode_init,
    encode_init,
    parse_line,
    read_board,
    read_init,
)
from ontheclock.adapters.espn.mapping import build_context
from ontheclock.adapters.espn.players import PlayerResolver
from ontheclock.adapters.espn.schemas import EspnLeague
from ontheclock.adapters.espn.source import EspnDraftSource
from ontheclock.domain.models import DraftContext
from ontheclock.engine import DraftEngine
from tests.espn_helpers import espn_league
from tests.fuzz.strategies import examples
from tests.fuzz.test_fuzz_engine import check_invariants

NOW = datetime(2027, 8, 28, 19, 0, tzinfo=UTC)
LEAGUE = 424242

COMMANDS = [
    "SELECTED",
    "SELECTING",
    "CLOCK",
    "STATE",
    "AUTODRAFT",
    "INIT",
    "NOMINATION",
    "BID",
    "SOLD",
    "TOKEN",
    "PING",
    "selected",
    "AUTOSUGGEST",
]

words = st.one_of(
    st.integers(-20_000, 20_000).map(str),
    st.integers(-(2**63), 2**63).map(str),
    st.sampled_from(["true", "false", "", "-", "0x10", "1e3", "NaN", "{ABC-123}", "#" * 9]),
    st.text(max_size=12),
)


@settings(max_examples=examples(1500))
@given(
    command=st.sampled_from(COMMANDS),
    args=st.lists(words, max_size=7),
    sep=st.sampled_from([" ", "  ", "\t"]),
)
def test_any_line_parses_without_raising(command: str, args: list[str], sep: str) -> None:
    parse_line(sep.join([command, *args]), league_id=LEAGUE)
    parse_line(sep.join([command, *args]))


@settings(max_examples=examples(500))
@given(line=st.text(max_size=300))
def test_any_text_parses_without_raising(line: str) -> None:
    parse_line(line, league_id=LEAGUE)


@settings(max_examples=examples(500))
@given(raw=st.binary(max_size=4000), league=st.sampled_from([None, 0, LEAGUE, -1]))
def test_any_init_blob_decodes_without_raising(raw: bytes, league: int | None) -> None:
    blob = base64.b64encode(raw).decode()
    decode_init(blob, league_id=league)
    read_init(blob, league_id=league)
    read_board(blob, league_id=league or 0)
    read_init(blob[: len(blob) // 2] + "%%", league_id=league)


def _context(draft_type: str, team_ids: list[int], pick_order: list[int] | None) -> DraftContext:
    league = EspnLeague.model_validate(
        espn_league(draft_type=draft_type, teams=team_ids, pick_order=pick_order)
    )
    ctx, _ = build_context(league, draft_id="espn-x", league_id=str(LEAGUE), season="2027")
    return ctx


@st.composite
def espn_rooms(draw: st.DrawFn) -> tuple[DraftContext, list[str]]:
    draft_type = draw(st.sampled_from(["SNAKE", "SNAKE", "AUCTION", "LINEAR"]))
    n = draw(st.integers(2, 12))
    team_ids = sorted(draw(st.lists(st.integers(1, 20), min_size=n, max_size=n, unique=True)))
    order_kind = draw(st.sampled_from(["set", "set", "empty"]))
    pick_order = draw(st.permutations(team_ids)) if order_kind == "set" else []
    ctx = _context(draft_type, team_ids, list(pick_order))
    teams = st.sampled_from([*team_ids, 0, 21, 64, 65])
    players = st.integers(1, 40).map(lambda i: 3000 + i) | st.sampled_from([-16001, -16008, 0])
    lines: list[str] = []
    for _ in range(draw(st.integers(0, 60))):
        kind = draw(
            st.sampled_from(
                ["sel"] * 6
                + ["selecting", "state", "init", "clock", "auto", "nom", "bid", "sold", "sold"]
            )
        )
        team, player = draw(teams), draw(players)
        if kind == "sel":
            lines.append(f"SELECTED {team} {player} {draw(st.integers(1, 20))}")
        elif kind == "selecting":
            lines.append(f"SELECTING {team} 30000")
        elif kind == "state":
            lines.append(f"STATE {draw(st.integers(0, 3))}")
        elif kind == "clock":
            lines.append(f"CLOCK {draw(st.sampled_from([0, 2, 4, 6]))} 5000 {team} {player} 3")
        elif kind == "auto":
            lines.append(f"AUTODRAFT {team} {str(draw(st.booleans())).lower()}")
        elif kind == "nom":
            lines.append(f"NOMINATION {team} 30000")
        elif kind == "bid":
            lines.append(f"BID {team} {player} {draw(st.integers(0, 250))} 30000 20000")
        elif kind == "sold":
            lines.append(f"SOLD {team} {player} 20 {draw(st.integers(0, 250))} 1")
        else:
            made = draw(st.lists(st.tuples(st.sampled_from(team_ids), players), max_size=n * 2))
            auction = ctx.settings.draft_type.value == "auction"
            size = (
                None
                if auction
                else draw(st.sampled_from([None, len(made), ctx.settings.total_picks]))
            )
            blob = encode_init(
                made,
                league_id=LEAGUE,
                board_size=size,
                prices=[draw(st.integers(1, 90)) for _ in made] if auction and made else None,
            )
            lines.append(f"INIT {blob} {'#' * 8}")
    return ctx, lines


@pytest.mark.timeout(90)  # 150 whole rooms: 7 s alone, 29 s seen on a busy runner
@settings(max_examples=examples(150))
@given(room=espn_rooms())
def test_any_room_builds_a_board_the_engine_accepts(room: tuple[DraftContext, list[str]]) -> None:
    ctx, lines = room
    board = PickTracker(ctx, PlayerResolver(None, {}))
    engine = DraftEngine(ctx)
    for line in lines:
        engine.apply_all(board.apply(parse_line(line, league_id=LEAGUE), NOW))
        check_invariants(engine)
    event(f"picks: {min(len(engine.picks), 10) // 5 * 5}+, {ctx.settings.draft_type.value}")
    # The tracker's own board and the engine agree on every pick.
    assert {n: p.player.player_key for n, p in board.picks.items()} == {
        p.pick_no: p.player.player_key for p in engine.picks
    }


@settings(max_examples=examples(150))
@given(room=espn_rooms(), chunks=st.integers(1, 5))
def test_any_batches_push_without_raising(
    room: tuple[DraftContext, list[str]], chunks: int
) -> None:
    ctx, lines = room
    source = EspnDraftSource(ctx, PlayerResolver(None, {}), now=lambda: NOW)
    size = max(1, len(lines) // chunks)
    for start in range(0, max(len(lines), 1), size):
        result = source.push(lines[start : start + size])
        assert result.picks == len(source.tracker.picks)
