"""Sleeper's player list is parsed with only the fields its readers use. A reader that
starts using another must add it to its set, or these fail."""

import httpx

from ontheclock.adapters.espn.players import SleeperIndex
from ontheclock.adapters.sleeper import SharedSleeperClient, SleeperClient
from ontheclock.lineups.milestone_reads import PLAYER_FIELDS, parse_people
from ontheclock.sessions.depth_chart import condition_chart, depth_chart
from ontheclock.sessions.espn_players import LIST_FIELDS
from ontheclock.waivers.stand_in import LISTED_FIELDS, listed_players

PLAYER = {
    "player_id": "1",
    "position": "RB",
    "fantasy_positions": ["RB"],
    "full_name": "Made Up",
    "first_name": "Made",
    "last_name": "Up",
    "team": "KC",
    "espn_id": 11,
    "yahoo_id": 12,
    "birth_date": "2000-01-02",
    "years_exp": 3,
    "status": "Active",
    "injury_status": "Questionable",
    "injury_body_part": "Ankle",
    "depth_chart_position": "RB",
    "depth_chart_order": 2,
    "college": "Nowhere",
    "metadata": {"rookie_year": "2023"},
}
# A second man with no full name and only a fantasy position we count.
OTHER = {**PLAYER, "player_id": "2", "full_name": None, "position": "CB", "status": "Inactive"}
LIST = {"1": PLAYER, "2": OTHER}


async def read(fields: frozenset[str]) -> object:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=LIST)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        plain = await SleeperClient(http=http).get_raw_players(fields)
        # The server's own client wraps the read twice over; the fields must get through.
        assert await SharedSleeperClient(http=http).get_raw_players(fields) == plain
        return plain


async def test_the_kept_fields_are_all_the_shared_list_reads() -> None:
    cut = await read(LIST_FIELDS)
    assert "college" not in cut["1"]  # type: ignore[index]
    assert SleeperIndex.from_payload(cut).players == SleeperIndex.from_payload(LIST).players
    assert depth_chart(cut) == depth_chart(LIST) != {}
    assert condition_chart(cut) == condition_chart(LIST) != {}


async def test_the_milestones_and_stand_in_fields_are_all_they_read() -> None:
    assert parse_people(await read(PLAYER_FIELDS)) == parse_people(LIST) != {}
    assert listed_players(await read(LISTED_FIELDS)) == listed_players(LIST) != {}
