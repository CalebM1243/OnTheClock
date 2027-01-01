"""Two answers that are easy to get wrong (issue #2431): a Sleeper league that doesn't say
how many teams it has, and an ESPN league whose copy is still in memory."""

from __future__ import annotations

import asyncio
import json
import zlib
from dataclasses import replace
from datetime import datetime, timedelta

from ontheclock.alerts_push.espn import EspnWaiverReader
from ontheclock.alerts_push.store import League, PushStore
from ontheclock.waivers.espn import EspnWaiverSnapshot
from ontheclock.waivers.espn_store import Kept
from ontheclock.waivers.matchup import EASTERN, Slate
from tests.unit.test_alerts_deadline_day import Fakes, at, fakes, on, run, store
from tests.unit.test_alerts_espn import kept
from tests.unit.test_espn_injury_news import SEASON, SNAPSHOT, WEEK

__all__ = ["fakes", "store"]  # the fixtures


async def test_a_sleeper_league_that_doesnt_say_its_size_is_still_told(
    store: PushStore, fakes: Fakes
) -> None:
    on(store)
    fakes.sleeper()
    del fakes.leagues["1"]["total_rosters"]
    said = await run(fakes, at(20, 9), at(20, 15))
    assert said == [at(20, 12)]
    assert fakes.sent[0]["title"] == "Trades close Monday"


def test_the_espn_copy_in_memory_is_used_over_what_was_uploaded() -> None:
    """The copy in memory has had the day's injury news; the upload has not."""
    now = datetime(2027, 9, 28, 20, 0, tzinfo=EASTERN)
    run_at = now + timedelta(days=1, hours=7)  # not tonight
    base = EspnWaiverSnapshot.model_validate(SNAPSHOT)
    on_waivers = {"status": "WAIVERS", "waiver_process_date": int(run_at.timestamp() * 1000)}
    in_memory = base.model_copy(
        update={
            "season": SEASON,
            "period": WEEK,
            "final_scoring_period": 17,
            "players": [p.model_copy(update=on_waivers) for p in base.players],
            "teams": [t.model_copy(update={"players": []}) for t in base.teams],
        }
    )
    over = SNAPSHOT | {"season": SEASON, "period": WEEK, "finalScoringPeriod": WEEK - 1}
    made: Kept = replace(
        kept(now - timedelta(hours=1)),
        upload=zlib.compress(json.dumps(over).encode()),
        snapshot=in_memory,
    )

    async def tab(account: int, league_id: str) -> tuple[None, Kept]:
        return None, made

    reader = EspnWaiverReader(tab, clock=lambda: now)  # type: ignore[arg-type]
    league = League("espn", "11111111", waivers=True)
    found = asyncio.run(reader.evening(1, league, Slate(SEASON, WEEK, {}), now))
    assert found.run == run_at
