"""Consensus-rank blend: file reading, the blend itself, and the live source's fallbacks.

All data here is made up (same shapes as the real files)."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest

from ontheclock.adapters.consensus import MIN_PLAYERS, consensus_ranks, sleeper_ids
from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow, season_baselines
from ontheclock.domain.models import ScoringSettings
from ontheclock.sessions.consensus import ConsensusSource, blend_label, blended_fetch
from ontheclock.valuation.blend import blend_rows

HEADER = "fp_page,page_type,ecr_type,player,id,pos,team,ecr,sd,scrape_date\n"


def row(pid: str, pos: str, ppr: float, **extra: float) -> dict[str, Any]:
    return {
        "player_id": pid,
        "company": "madeup",
        "player": {"position": pos, "first_name": "P", "last_name": pid, "team": "KC"},
        "stats": {"pts_ppr": ppr, "pts_std": ppr - 50.0, "rec": 50.0, "adp_ppr": 10.0, "gp": 17.0, **extra},
    }


def rows(*specs: dict[str, Any]) -> list[SleeperStatRow]:
    return STAT_ROWS.validate_python(list(specs))


def ecr_csv(entries: list[tuple[str, float]], day: str, *, page: str = "/nfl/rankings/ppr-cheatsheets.php", kind: str = "ro") -> str:
    return "".join(f"{page},redraft,{kind},Name,{fp},WR,KC,{rank},1.0,{day}\n" for fp, rank in entries)


def ids_csv(pairs: list[tuple[str, str]]) -> str:
    return "fantasypros_id,sleeper_id,name\n" + "".join(f"{fp},{sl},x\n" for fp, sl in pairs)


def many(n: int, day: str) -> str:
    return ecr_csv([(f"f{i}", float(i + 1)) for i in range(n)], day)


IDS = {f"f{i}": f"s{i}" for i in range(200)}


# --- reading the files ------------------------------------------------------


def test_reads_newest_snapshot_before_the_date() -> None:
    text = HEADER + many(MIN_PLAYERS, "2025-08-15") + many(MIN_PLAYERS, "2025-08-22") + many(MIN_PLAYERS, "2025-08-29")
    got = consensus_ranks(text, IDS, before=date(2025, 8, 25))
    assert got.scraped == date(2025, 8, 22)
    assert got.ranks["s0"] == 1.0


def test_snapshot_on_the_draft_day_is_not_used() -> None:
    text = HEADER + many(MIN_PLAYERS, "2025-08-22") + many(MIN_PLAYERS, "2025-08-25")
    assert consensus_ranks(text, IDS, before=date(2025, 8, 25)).scraped < date(2025, 8, 25)


def test_skips_other_ranking_kinds_and_bad_rows() -> None:
    text = (
        HEADER
        + many(MIN_PLAYERS, "2025-08-22")
        + ecr_csv([("f1", 0.5)], "2025-08-22", kind="do")
        + ecr_csv([("f2", 0.5)], "2025-08-22", page="ros-ppr-overall")
        + "garbage,row\n"
        + ecr_csv([("f3", float("nan"))], "2025-08-22")
        + ecr_csv([("f4", 3.0)], "not-a-date")
        + ecr_csv([("unknown", 1.0)], "2025-08-22")
    )
    got = consensus_ranks(text, IDS)
    assert got.ranks["s1"] == 2.0 and got.ranks["s2"] == 3.0
    assert len(got.ranks) == MIN_PLAYERS


def test_too_small_or_empty_rankings_are_refused() -> None:
    with pytest.raises(ValueError):
        consensus_ranks(HEADER + many(MIN_PLAYERS - 1, "2025-08-22"), IDS)
    with pytest.raises(ValueError):
        consensus_ranks("", IDS)
    with pytest.raises(ValueError):
        consensus_ranks(HEADER + many(MIN_PLAYERS, "2025-08-22"), IDS, before=date(2025, 1, 1))


def test_id_map() -> None:
    got = sleeper_ids(ids_csv([("1", "100"), ("2", "NA"), ("", "5"), ("1", "999")]))
    assert got == {"1": "100"}
    with pytest.raises(ValueError):
        sleeper_ids("fantasypros_id,sleeper_id\nNA,NA\n")


def test_oversized_file_is_refused() -> None:
    from ontheclock.adapters import consensus

    with pytest.raises(ValueError):
        consensus_ranks(b"x" * (consensus.MAX_BYTES + 1), IDS)


# --- the blend -----------------------------------------------------------------


def wrs() -> list[SleeperStatRow]:
    return rows(row("a", "WR", 300.0), row("b", "WR", 200.0), row("c", "WR", 100.0))


def ppr(result_rows: tuple[SleeperStatRow, ...] | list[SleeperStatRow]) -> dict[str, float]:
    return {r.player_id: r.stats["pts_ppr"] for r in result_rows}


def test_blend_moves_toward_the_consensus_order() -> None:
    # Experts have c first and a last: c takes the top of Sleeper's own curve.
    got = blend_rows(wrs(), {"c": 1.0, "b": 2.0, "a": 3.0}, 0.25)
    assert ppr(got.rows) == pytest.approx({"a": 0.75 * 300 + 0.25 * 100, "b": 200.0, "c": 0.75 * 100 + 0.25 * 300})
    assert got.blended == 3


def test_blend_scales_counting_stats_not_adp_or_rates() -> None:
    got = blend_rows(wrs(), {"c": 1.0, "b": 2.0, "a": 3.0}, 0.5)
    c = next(r for r in got.rows if r.player_id == "c")
    assert c.stats["rec"] == pytest.approx(100.0)  # factor 2
    assert c.stats["pts_std"] == pytest.approx(100.0)
    assert c.stats["adp_ppr"] == 10.0 and c.stats["gp"] == 17.0


def test_weight_zero_and_no_ranks_change_nothing() -> None:
    base = wrs()
    assert blend_rows(base, {"c": 1.0}, 0.0).rows == tuple(base)
    assert blend_rows(base, {}, 0.25).rows == tuple(base)
    with pytest.raises(ValueError):
        blend_rows(base, {}, 1.5)


def test_unranked_players_rookies_and_other_positions_keep_sleeper() -> None:
    base = rows(
        row("a", "WR", 300.0),
        row("b", "WR", 200.0),
        row("rookie", "WR", 150.0),  # not in the consensus file yet
        row("k", "K", 120.0),
        row("tiny", "WR", 0.5),
    )
    got = ppr(blend_rows(base, {"b": 1.0, "a": 2.0, "k": 1.0, "tiny": 3.0}, 0.25).rows)
    assert got["rookie"] == 150.0 and got["k"] == 120.0 and got["tiny"] == 0.5
    # b takes the 1st of the curve (300), a the 2nd (200): the rookie keeps his place.
    assert got["b"] == pytest.approx(0.75 * 200 + 0.25 * 300)
    assert got["a"] == pytest.approx(0.75 * 300 + 0.25 * 200)


def test_positions_blend_separately() -> None:
    base = rows(row("q", "QB", 350.0), row("w", "WR", 100.0))
    # Overall ranks put the receiver first; within each position each is first already.
    assert ppr(blend_rows(base, {"w": 1.0, "q": 2.0}, 0.5).rows) == {"q": 350.0, "w": 100.0}


def test_blended_rows_still_score() -> None:
    got = blend_rows(wrs(), {"c": 1.0, "b": 2.0, "a": 3.0}, 0.25)
    board = season_baselines(got.rows, ScoringSettings())
    assert len(board.baselines) == 3


# --- the live source --------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


GOOD = ((HEADER + many(MIN_PLAYERS, "2026-08-21")).encode(), ids_csv([(f"f{i}", f"s{i}") for i in range(200)]).encode())


def source(answers: list[Any], clock: Clock, **kw: Any) -> ConsensusSource:
    async def fetch() -> tuple[bytes, bytes]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if answer == "hang":
            await asyncio.sleep(3600)
        return answer

    return ConsensusSource(fetch, clock=clock, **kw)


def test_source_reads_once_a_day_and_keeps_old_ranks_when_a_read_fails() -> None:
    clock = Clock()
    src = source([GOOD, RuntimeError("down")], clock, refresh_seconds=100, retry_seconds=10)

    async def go() -> None:
        first = await src.ranks()
        assert first is not None and src.reads == 1
        assert await src.ranks() is first and src.reads == 1
        clock.now = 150
        assert await src.ranks() is first  # read failed: the old ranks stay
        assert src.reads == 2
        clock.now = 155
        assert await src.ranks() is first and src.reads == 2  # no retry yet

    asyncio.run(go())


def test_source_gives_none_on_garbage_or_a_hang() -> None:
    clock = Clock()

    async def go() -> None:
        assert await source([(b"junk", b"junk")], clock).ranks() is None
        assert await source(["hang"], clock, timeout_seconds=0.05).ranks() is None

    asyncio.run(asyncio.wait_for(go(), 10))


def test_concurrent_asks_share_one_read() -> None:
    clock = Clock()
    src = source([GOOD], clock)

    async def go() -> None:
        got = await asyncio.gather(*(src.ranks() for _ in range(5)))
        assert all(g is got[0] for g in got) and src.reads == 1

    asyncio.run(go())


def projection_rows() -> list[SleeperStatRow]:
    return rows(*(row(f"s{i}", "WR", 300.0 - i) for i in range(MIN_PLAYERS)))


def test_blended_fetch_falls_back_to_sleeper_alone_when_the_source_is_down() -> None:
    clock = Clock()
    down = source([RuntimeError("down")], clock)

    async def fetch(season: str) -> list[SleeperStatRow]:
        return projection_rows()

    got = asyncio.run(blended_fetch(fetch, down)("2026"))
    assert got == projection_rows()


def test_blended_fetch_names_the_blend() -> None:
    clock = Clock()
    # Reverse the order so the blend changes players.
    text = HEADER + ecr_csv([(f"f{i}", float(MIN_PLAYERS - i)) for i in range(MIN_PLAYERS)], "2026-08-21")
    up = source([(text.encode(), GOOD[1])], clock)

    async def fetch(season: str) -> list[SleeperStatRow]:
        return projection_rows()

    got = asyncio.run(blended_fetch(fetch, up, 0.25)("2026"))
    assert {r.company for r in got} == {f"madeup + {blend_label(0.25)}"}
    assert got[0].stats["pts_ppr"] < 300.0
    board = season_baselines(got, ScoringSettings())
    assert board.source is not None and "consensus" in board.source


def test_blended_fetch_passes_projection_errors_through() -> None:
    clock = Clock()

    async def fetch(season: str) -> list[SleeperStatRow]:
        raise RuntimeError("sleeper down")

    with pytest.raises(RuntimeError):
        asyncio.run(blended_fetch(fetch, source([GOOD], clock))("2026"))
