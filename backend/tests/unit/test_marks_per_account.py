"""Autopick marks are the account's own (issue #1110).

What a user says about who is picking for a team changes that account's odds and advice
only. Accounts that said nothing, or the same, share one simulation; only a few different
sets of marks are simulated per draft at once; an account's marks go with the account.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, ClassVar, cast

from fastapi.testclient import TestClient

from ontheclock.account_data import caller_key
from ontheclock.accounts import AccountStore
from ontheclock.config import Settings
from ontheclock.domain import Presence
from ontheclock.main import create_app
from ontheclock.prediction.live import AvailabilityReport, LivePredictor
from ontheclock.sessions import DraftSession
from ontheclock.sessions.predictions import MAX_WORD_SETS, PredictionService
from tests.conftest import FakeSleeperAPI
from tests.unit.test_predictions_service import QUICK, Followed, Workshop, settle
from tests.unit.test_presence import (
    DRAFT,
    FAST,
    LIVE_ID,
    _autopick_of,
    _espn,
    two_ways,
)
from tests.unit.test_presence import (
    models_dir as models_dir,
)
from tests.unit.test_sessions_advice import Odds, Sleeper, report_for, service_with

ALICE = caller_key(1)
BOB = caller_key(2)
CAROL = caller_key(3)


def _service(workshop: Workshop | None = None) -> tuple[Workshop, PredictionService]:
    workshop = workshop or Workshop()
    workshop.model = two_ways()
    return workshop, PredictionService(workshop.predictor_for, QUICK)


async def test_one_account_marking_a_team_leaves_the_others_odds_untouched() -> None:
    workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        before = await service.availability(draft.session, "m1", client=BOB)
        assert _autopick_of(before, "m3") not in (0.0, 1.0)
        said = service.set_presence(draft.session, "m3", Presence.AUTOPICK, ALICE)
        assert said == {"m3": Presence.AUTOPICK}
        mine = await service.availability(draft.session, "m1", client=ALICE)
        assert _autopick_of(mine, "m3") == 1.0
        # Bob's report is the very one he had: equal field for field, and still current.
        theirs = await service.availability(draft.session, "m1", client=BOB)
        assert theirs is before
        assert service.is_current(draft.session, before, BOB)
        assert not service.is_current(draft.session, before, ALICE)
        # Nobody's words show to another account, nor to a caller with no account.
        assert service.presence(draft.session, BOB) == {}
        assert service.presence(draft.session) == {}
        assert service.presence(draft.session, ALICE) == {"m3": Presence.AUTOPICK}
        # And not to advice: Bob's recent report is his own.
        assert service.recent(draft.session, "m1", BOB) is before
        assert service.recent(draft.session, "m1", ALICE) is mine
        assert service.words(draft.session, BOB) == ()
        assert service.words(draft.session, ALICE) == (("m3", "autopick"),)
        # Taking it back is the account's own too.
        service.set_presence(draft.session, "m3", Presence.AUTO, ALICE)
        assert (await service.availability(draft.session, "m1", client=ALICE)).opponents == (
            before.opponents
        )
    finally:
        await service.close()
        assert workshop.calls >= 2


async def test_two_accounts_that_say_the_same_share_one_simulation() -> None:
    _workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        for who in (ALICE, BOB):
            service.set_presence(draft.session, "m3", Presence.AUTOPICK, who)
        reports = [
            await service.availability(draft.session, "m1", client=who) for who in (ALICE, BOB)
        ]
        assert reports[0] is reports[1]
        assert service.simulations == 1
    finally:
        await service.close()


async def test_ten_viewers_who_said_nothing_cost_one_simulation_per_pick() -> None:
    workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        viewers = [caller_key(n) for n in range(10)] + ["203.0.113.9", None]
        for _pick in range(2):
            reports = await asyncio.gather(
                *(service.availability(draft.session, "m1", client=who) for who in viewers)
            )
            assert all(report is reports[0] for report in reports)
            draft.pick()
        assert service.simulations == 2  # one per pick, not one per viewer
        assert workshop.calls == 2
    finally:
        await service.close()


async def test_a_second_accounts_marks_do_not_wait_behind_the_first() -> None:
    """Different marks are different simulations, each shared by whoever holds them."""
    _workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        service.set_presence(draft.session, "m3", Presence.AUTOPICK, ALICE)
        service.set_presence(draft.session, "m3", Presence.PRESENT, BOB)
        a, b, nobody = await asyncio.gather(
            service.availability(draft.session, "m1", client=ALICE),
            service.availability(draft.session, "m1", client=BOB),
            service.availability(draft.session, "m1", client=CAROL),
        )
        assert (_autopick_of(a, "m3"), _autopick_of(b, "m3")) == (1.0, 0.0)
        assert _autopick_of(nobody, "m3") not in (0.0, 1.0)
        assert service.simulations == 3
    finally:
        await service.close()


async def test_the_same_espn_league_id_does_not_share_marks_between_accounts() -> None:
    """The uploader supplies the league id, so another account that opens a feed with the
    same league id must not be able to change this account's odds."""
    _workshop, service = _service()
    mine, theirs = _espn("feed-mine"), _espn("feed-theirs")
    for followed in (mine, theirs):
        followed.pick()
    try:
        seen = await service.availability(mine.session, "m1", client=ALICE)
        service.set_presence(theirs.session, "m3", Presence.AUTOPICK, BOB)  # same league id
        assert service.presence(mine.session, ALICE) == {}
        assert service.presence(theirs.session, BOB) == {"m3": Presence.AUTOPICK}
        again = await service.availability(mine.session, "m1", client=ALICE)
        assert again is seen
        assert service.is_current(mine.session, seen, ALICE)
        assert _autopick_of(again, "m3") not in (0.0, 1.0)
        # Each one's marks survive opening the room again, under a new feed id.
        reloaded = _espn("feed-reloaded")
        reloaded.pick()
        assert service.presence(reloaded.session, BOB) == {"m3": Presence.AUTOPICK}
        assert service.presence(reloaded.session, ALICE) == {}
        marked = await service.availability(reloaded.session, "m1", client=BOB)
        assert _autopick_of(marked, "m3") == 1.0
        mine_again = await service.availability(reloaded.session, "m1", client=ALICE)
        assert _autopick_of(mine_again, "m3") not in (0.0, 1.0)
    finally:
        await service.close()


async def _four_sets_running(
    service: PredictionService, workshop: Workshop, draft: Followed
) -> tuple[list[str], list[asyncio.Task[AvailabilityReport]]]:
    """Four accounts with different marks, all being simulated (held there)."""
    accounts = [caller_key(n) for n in range(1, MAX_WORD_SETS + 2)]
    for index, who in enumerate(accounts):
        service.set_presence(draft.session, f"m{index % 4 + 1}", Presence.AUTOPICK, who)
    service.set_presence(draft.session, "m2", Presence.PRESENT, accounts[4])
    workshop.hold()
    tasks = [
        asyncio.create_task(service.availability(draft.session, "m1", client=who))
        for who in accounts[:MAX_WORD_SETS]
    ]
    await settle()
    assert len(service._drafts[draft.draft_id].running) == MAX_WORD_SETS
    return accounts, tasks


async def test_a_fifth_set_of_marks_waits_and_sees_the_shared_odds() -> None:
    workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        accounts, tasks = await _four_sets_running(service, workshop, draft)
        late, twice = (
            asyncio.create_task(service.availability(draft.session, "m1", client=accounts[4]))
            for _ in range(2)
        )
        await settle()
        workshop.gate.set()
        first = await asyncio.gather(*tasks)
        waiting = await late
        # Asking again hands back the same object: nothing changes for a watching channel.
        assert await twice is waiting
        assert all(not report.marks_waiting for report in first)
        assert waiting.marks_waiting
        shared = await service.availability(draft.session, "m1")
        assert waiting.opponents == shared.opponents
        # An account with nothing to say, or with marks already simulated, is never held.
        assert not (await service.availability(draft.session, "m1", client=ALICE)).marks_waiting
        again = await service.availability(draft.session, "m1", client=accounts[0])
        assert not again.marks_waiting
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_place_frees_when_a_set_of_marks_is_given_up() -> None:
    workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        accounts, tasks = await _four_sets_running(service, workshop, draft)
        late = asyncio.create_task(service.availability(draft.session, "m1", client=accounts[4]))
        await settle()
        workshop.gate.set()
        await asyncio.gather(*tasks)
        assert (await late).marks_waiting
        # Nobody holds the first set once its account takes every mark back.
        service.set_presence(draft.session, "m1", Presence.AUTO, accounts[0])
        assert draft.notified >= 1  # whoever watches is told to ask again
        own = await service.availability(draft.session, "m1", client=accounts[4])
        assert not own.marks_waiting
        assert _autopick_of(own, "m2") == 0.0  # its own mark, now simulated
    finally:
        workshop.gate.set()
        await service.close()


async def test_deleting_an_account_drops_its_marks_and_only_its_marks() -> None:
    _workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        service.set_presence(draft.session, "m3", Presence.AUTOPICK, ALICE)
        service.set_presence(draft.session, "m2", Presence.PRESENT, BOB)
        mine = await service.availability(draft.session, "m1", client=ALICE)
        bobs = await service.availability(draft.session, "m1", client=BOB)
        assert (service.count(1), service.count(2), service.count(3)) == (1, 1, 0)
        assert service.forget(1) == 1
        assert service.count(1) == 0 == service.forget(1)
        assert service.presence(draft.session, ALICE) == {}
        assert service.presence(draft.session, BOB) == {"m2": Presence.PRESENT}
        assert await service.availability(draft.session, "m1", client=BOB) is bobs
        # Gone, so a report made with its marks is no longer served to anyone.
        assert service.recent(draft.session, "m1", ALICE) is not mine
        assert _autopick_of(
            await service.availability(draft.session, "m1", client=ALICE), "m3"
        ) not in (
            0.0,
            1.0,
        )
    finally:
        await service.close()


async def test_one_account_cannot_push_out_anothers_marks() -> None:
    _workshop, service = _service()
    drafts = [Followed(f"d{n}") for n in range(12)]
    try:
        service.set_presence(drafts[0].session, "m2", Presence.AUTOPICK, BOB)
        for followed in drafts:
            service.set_presence(followed.session, "m3", Presence.AUTOPICK, ALICE)
        assert service.count(1) <= 8
        assert service.presence(drafts[0].session, BOB) == {"m2": Presence.AUTOPICK}
    finally:
        await service.close()


# ------------------------------------------------------------------- the routes


def test_the_sleeper_routes_keep_marks_per_account(
    fake_sleeper: FakeSleeperAPI, models_dir: Path, tmp_path: Path
) -> None:
    fake_sleeper.load_scenario("league_snake_3rr")
    picks_path = f"/draft/{LIVE_ID}/picks"
    fake_sleeper.responses[picks_path] = list(fake_sleeper.responses[picks_path])[:10]
    accounts = tmp_path / "accounts.sqlite3"
    with AccountStore(accounts) as store:
        keys = {name: store.create(name)[1] for name in ("alice", "bob")}
    settings = Settings(
        environment="production",
        accounts_db=accounts,
        admin_token="a" * 40,  # type: ignore[arg-type]
        api_requests_per_minute=100_000,
        sleeper_retry_backoff_seconds=0,
        models_dir=models_dir,
        prediction_runs=200,
    )

    def auth(who: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {keys[who]}"}

    with TestClient(create_app(settings, polling=FAST)) as api:
        seat = api.get(f"{DRAFT}/live", headers=auth("bob")).json()["snapshot"]["context"][
            "slotToManagerId"
        ]["5"]

        def opponent(who: str) -> dict[str, Any]:
            report = api.get(f"{DRAFT}/availability", params={"slot": 3}, headers=auth(who))
            assert report.status_code == 200, report.text
            (found,) = [o for o in report.json()["opponents"] if o["managerId"] == seat]
            return dict(found)

        bob_before = api.get(
            f"{DRAFT}/availability", params={"slot": 3}, headers=auth("bob")
        ).json()
        assert opponent("alice")["presence"] == "auto"
        said = api.put(
            f"{DRAFT}/presence",
            params={"slot": 5},
            json={"presence": "autopick"},
            headers=auth("alice"),
        )
        assert said.json() == {"teams": [{"slot": 5, "presence": "autopick"}]}
        assert (opponent("alice")["presence"], opponent("alice")["autopickProbability"]) == (
            "autopick",
            1.0,
        )
        # Bob's report is equal field for field to the one he had.
        bob_after = api.get(f"{DRAFT}/availability", params={"slot": 3}, headers=auth("bob")).json()
        assert bob_after == bob_before
        assert opponent("bob")["presence"] == "auto"
        # What Bob says comes back as his own, not as Alice's.
        bobs = api.put(
            f"{DRAFT}/presence",
            params={"slot": 2},
            json={"presence": "present"},
            headers=auth("bob"),
        )
        assert bobs.json() == {"teams": [{"slot": 2, "presence": "present"}]}
        assert api.put(
            f"{DRAFT}/presence",
            params={"slot": 5},
            json={"presence": "auto"},
            headers=auth("alice"),
        ).json() == {"teams": []}
        assert opponent("alice")["presence"] == "auto"
        # Deleting the account drops what it said (the holder is registered).
        counts = cast(Any, api.app).state.account_data.counts(1)
        assert counts["autopick-marks"] == 0


# ------------------------------------------------- what the reviewer's mutants found


class Deaf(Workshop):
    """A workshop whose simulations ignore the stop signal, as one that is already past
    its last check when it is told to stop does."""

    def predictor_for(self, context: Any) -> LivePredictor:
        predictor = super().predictor_for(context)
        real = predictor.predict

        def predict(*args: Any, **kwargs: Any) -> AvailabilityReport:
            return real(*args, **{**kwargs, "stop": None})

        predictor.predict = predict  # type: ignore[method-assign]
        return predictor


async def test_a_simulation_that_ends_after_its_marks_were_given_up_leaves_no_report() -> None:
    workshop, service = _service(Deaf())
    draft = Followed()
    draft.pick()
    try:
        service.set_presence(draft.session, "m3", Presence.AUTOPICK, ALICE)
        workshop.hold()
        task = asyncio.create_task(service.availability(draft.session, "m1", client=ALICE))
        await workshop.wait_started()
        service.set_presence(draft.session, "m3", Presence.AUTO, ALICE)  # nobody holds them now
        workshop.gate.set()
        report = await task  # the waiter still gets what it asked for ...
        assert _autopick_of(report, "m3") == 1.0
        # ... but nothing is kept for marks that nobody holds.
        assert service._drafts[draft.draft_id].reports == {}
    finally:
        workshop.gate.set()
        await service.close()


async def test_a_place_that_frees_wakes_those_waiting_for_one() -> None:
    _workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        service.set_presence(draft.session, "m3", Presence.AUTOPICK, ALICE)
        shared = await service.availability(draft.session, "m1")
        kept = service._drafts[draft.draft_id]
        waiting = shared.model_copy(update={"marks_waiting": True})
        kept.waiting_marks[("m1", (("m2", "present"),))] = (shared, waiting)
        woken = draft.notified
        await service.availability(draft.session, "m1", client=ALICE)  # a job ends
        assert draft.notified == woken + 1
        assert kept.waiting_marks == {}
    finally:
        await service.close()


async def test_a_waiting_account_gets_the_shared_odds_of_each_new_board() -> None:
    workshop, service = _service()
    draft = Followed()
    draft.pick()
    try:
        accounts, tasks = await _four_sets_running(service, workshop, draft)
        workshop.gate.set()
        await asyncio.gather(*tasks)
        draft.pick()  # a new board; all four places are taken again
        workshop.hold()
        again = [
            asyncio.create_task(service.availability(draft.session, "m1", client=who))
            for who in accounts[:MAX_WORD_SETS]
        ]
        await settle()
        late = asyncio.create_task(service.availability(draft.session, "m1", client=accounts[4]))
        await settle()
        workshop.gate.set()
        await asyncio.gather(*again)
        flagged = await late
        assert flagged.marks_waiting
        assert flagged.engine_version == draft.engine.version  # this board's, not the last
    finally:
        workshop.gate.set()
        await service.close()


def test_erasing_an_account_through_the_registry_drops_its_marks_only() -> None:
    app = create_app(Settings(environment="test"))
    with TestClient(app):
        service = app.state.predictions
        holders = app.state.account_data
        draft = Followed()
        service.set_presence(draft.session, "m3", Presence.AUTOPICK, caller_key(7))
        service.set_presence(draft.session, "m2", Presence.PRESENT, caller_key(8))
        assert holders.counts(7)["autopick-marks"] == 1
        assert holders.counts(8)["autopick-marks"] == 1
        assert holders.forget(7).counts == {"autopick-marks": 1}
        assert holders.counts(7)["autopick-marks"] == 0
        assert service.presence(draft.session, caller_key(7)) == {}
        assert service.presence(draft.session, caller_key(8)) == {"m2": Presence.PRESENT}


class ByMarks(Odds):
    """Stands in for the predictions with odds that differ by the asking account's marks
    (Alice and Carol said the same; Bob something else)."""

    MARKS: ClassVar[dict[str, Any]] = {
        ALICE: (("m3", "autopick"),),
        CAROL: (("m3", "autopick"),),
        BOB: (("m3", "present"),),
    }

    def __init__(self) -> None:
        super().__init__()
        self.made: dict[object, AvailabilityReport] = {}

    def words(self, session: DraftSession, client: str | None = None) -> Any:
        return self.MARKS.get(client or "", ())

    def recent(
        self, session: DraftSession, manager_id: str, client: str | None = None
    ) -> AvailabilityReport | None:
        key = self.words(session, client)
        if key not in self.made:
            chance = 0.1 if key == self.MARKS[ALICE] else 0.6
            self.made[key] = report_for(cast(Any, session), manager_id, chance)
        return self.made[key]

    def is_current(
        self, session: DraftSession, report: AvailabilityReport, client: str | None = None
    ) -> bool:
        return True


async def test_advice_is_kept_per_set_of_marks() -> None:
    """Two accounts with different marks on one draft each get advice on their own odds;
    each one's advice stays kept while the other asks (no recalculating in turns)."""
    followed = Followed()
    followed.pick()
    service = service_with(Sleeper(), ByMarks())
    try:
        first = await service.advice(followed.session, "m2", client=ALICE)
        other = await service.advice(followed.session, "m2", client=BOB)
        assert other is not first
        assert service.calculations == 2
        assert await service.advice(followed.session, "m2", client=ALICE) is first
        assert await service.advice(followed.session, "m2", client=BOB) is other
        assert service.calculations == 2
        # Someone with the same marks as Alice shares her calculation.
        assert await service.advice(followed.session, "m2", client=CAROL) is first
        assert service.calculations == 2
    finally:
        await service.close()
