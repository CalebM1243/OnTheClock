"""Stand-ins for the model and the prompts of a research run. Nothing here is real:
the "source packs" are filler text and the findings are made up."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from ontheclock.adapters.sleeper.projections import STAT_ROWS, SleeperStatRow
from ontheclock.domain.enums import Position
from ontheclock.research.client import ModelReply, ModelRequest, Prompt
from ontheclock.research.costs import ModelPrice, PriceList, Usage
from ontheclock.research.plan import CriterionSpec, ResearchPlayer, ResearchSettings
from ontheclock.research.players import ADP_KEYS
from ontheclock.research.prompts import GATHER_VERSION, JUDGE_VERSION
from ontheclock.research.store import ResearchStore, SourcePack, StoredFinding
from ontheclock.valuation.findings import Finding

TODAY = date(2027, 8, 20)
NOW = datetime(2027, 8, 20, 15, 0, tzinfo=UTC)
SEASON = "2027"

PRICES = PriceList(
    models={
        "gatherer": ModelPrice(input=Decimal("1"), output=Decimal("5")),
        "strong": ModelPrice(input=Decimal("2"), output=Decimal("10")),
        "light": ModelPrice(input=Decimal("1"), output=Decimal("5")),
        "strongest": ModelPrice(input=Decimal("4"), output=Decimal("20")),
    },
    search=Decimal("0.01"),
    as_of=date(2027, 8, 1),
    source="made up for tests",
)

GATHER_USED = Usage(input_tokens=50_000, output_tokens=4_000, searches=6)
JUDGE_USED = Usage(input_tokens=9_000, output_tokens=1_000)
TEAM_USED = Usage(input_tokens=20_000, output_tokens=1_000)
ESCALATE_USED = Usage(input_tokens=10_000, output_tokens=2_000)
REVIEW_USED = Usage(input_tokens=9_500, output_tokens=200)


def settings(**changes: Any) -> ResearchSettings:
    base: dict[str, Any] = {
        "season": SEASON,
        "gather_model": "gatherer",
        "strong_model": "strong",
        "light_model": "light",
        "escalate_model": "strongest",
        "call_timeout_seconds": 5.0,
        # Checking findings against their notes has tests of its own; the others are
        # about the calls of a plain run.
        "review": False,
    }
    return ResearchSettings(**{**base, **changes})


def player(
    number: int, team: str | None = "KC", position: Position = Position.RB
) -> ResearchPlayer:
    return ResearchPlayer(
        player_id=f"sleeper:{number}", name=f"Player {number}", position=position, team=team
    )


def links(player_id: str) -> tuple[str, ...]:
    """The pages the stand-in gatherer "read" about a player."""
    slug = player_id.replace(":", "-")
    return (f"https://example.com/{slug}/news", f"https://example.com/{slug}/stats")


def pack_for(
    one: ResearchPlayer,
    *,
    gathered_at: datetime = NOW,
    version: str = GATHER_VERSION,
    text: str | None = None,
) -> SourcePack:
    return SourcePack(
        player_id=one.player_id,
        name=one.name,
        team=one.team,
        season=SEASON,
        text=text or f"Made-up notes about {one.name}. " * 30,
        sources=links(one.player_id),
        gathered_at=gathered_at,
        model="gatherer",
        prompt_version=version,
    )


def board_rows(
    count: int,
    *,
    positions: tuple[str, ...] = ("RB",),
    points: Mapping[int, float | None] | None = None,
) -> list[SleeperStatRow]:
    """``count`` made-up players. Player ``n`` is drafted ``n``-th and is projected
    ``300 - n`` points, so the projections and the market agree unless ``points`` says
    otherwise for a player (``None``: no projection at all)."""
    rows: list[dict[str, Any]] = []
    for n in range(1, count + 1):
        projected = (points or {}).get(n, 300.0 - n)
        stats: dict[str, float] = {key: float(n) for key in ADP_KEYS}
        if projected is not None:
            stats["pts_std"] = projected
        rows.append(
            {
                "player_id": str(n),
                "stats": stats,
                "player": {
                    "first_name": "Player",
                    "last_name": str(n),
                    "position": positions[n % len(positions)],
                    "team": "KC",
                },
            }
        )
    return STAT_ROWS.validate_python(rows)


def made_up_finding(
    n: int | str, points_pct: float | None, *, criterion: str = "usage_role", **fields: Any
) -> Finding:
    """A finding about player ``n``. With usage's weight of 1 and full confidence the
    player's points change by ``points_pct``, up to a quarter either way."""
    return Finding(
        player_id=f"sleeper:{n}",
        criterion=criterion,
        points_pct=points_pct,
        confidence=fields.pop("confidence", 1.0),
        summary=fields.pop("summary", f"Made-up reason {n}."),
        as_of=TODAY,
        **fields,
    )


def keep_findings(
    store: ResearchStore,
    *findings: Finding,
    season: str = SEASON,
    version: str = JUDGE_VERSION,
    judged_at: datetime = NOW,
    disputed: bool = False,
) -> None:
    """File ``findings`` the way a finished run leaves them: each player's notes are
    in the folder, and each finding remembers the notes it was judged from.
    ``disputed`` files them as a checker objected to them and no second answer came."""
    for one in findings:
        pack = store.pack(season, one.player_id)
        if pack is None:
            about = ResearchPlayer(
                player_id=one.player_id,
                name=f"Player {one.player_id.split(':')[1]}",
                position=Position.RB,
                team="KC",
            )
            pack = pack_for(about).model_copy(update={"season": season})
            store.save_pack(pack)
        store.save_finding(
            season,
            StoredFinding(
                finding=one,
                model="judge",
                judged_at=judged_at,
                pack_digest=pack.digest,
                prompt_version=version,
                reviewed=disputed,
                objections=int(disputed),
            ),
        )


def finding_reply(spec: CriterionSpec, evidence: Sequence[object], **fields: Any) -> str:
    """A judge's answer that uses every effect its criterion may move."""
    amounts = {
        "points_pct": 0.05,
        "games_expected": 15.0,
        "spread_pct": 0.04,
        "upside_pct": 0.2,
    }
    body: dict[str, Any] = {
        "confidence": 0.8,
        "summary": f"A made-up {spec.criterion} finding.",
        "evidence": list(evidence),
    }
    body.update({key: value for key, value in amounts.items() if key in spec.effects})
    body.update(fields)
    return json.dumps(body)


class PlainPrompts:
    """Prompts that only name their step, so the stand-in model can tell which call
    it is answering: ``judge sleeper:1 usage_role``."""

    def gather(self, player: ResearchPlayer, season: str, today: date) -> Prompt:
        return Prompt("system", f"gather {player.player_id}")

    def judge(
        self, spec: CriterionSpec, player: ResearchPlayer, pack: SourcePack, today: date
    ) -> Prompt:
        return Prompt("system", f"judge {player.player_id} {spec.criterion}")

    def team(
        self, spec: CriterionSpec, team: str, packs: Sequence[SourcePack], today: date
    ) -> Prompt:
        members = ",".join(pack.player_id for pack in packs)
        return Prompt("system", f"team {team} {spec.criterion} {members}")

    def escalate(
        self,
        spec: CriterionSpec,
        player: ResearchPlayer,
        pack: SourcePack,
        first: Finding,
        today: date,
    ) -> Prompt:
        return Prompt("system", f"escalate {player.player_id} {spec.criterion} {first.confidence}")

    def review(
        self, player: ResearchPlayer, pack: SourcePack, finding: Finding, today: date
    ) -> Prompt:
        return Prompt("system", f"review {player.player_id} {finding.criterion}")

    def revise(
        self,
        spec: CriterionSpec,
        player: ResearchPlayer,
        pack: SourcePack,
        finding: Finding,
        objections: Sequence[str],
        today: date,
    ) -> Prompt:
        said = " | ".join(objections)
        return Prompt("system", f"revise {player.player_id} {spec.criterion} {said}")


Answer = ModelReply | BaseException | Callable[[ModelRequest], ModelReply]


@dataclass
class ScriptedModel:
    """Answers every call sensibly unless told otherwise.

    ``script`` maps the start of a prompt (``"judge sleeper:1 usage_role"``, or just
    ``"judge"``) to the answers for the calls that match, used up in order; the most
    specific match wins. An answer may be a reply, an exception to raise, or a
    function of the request.
    """

    spec_of: Callable[[str], CriterionSpec]
    script: dict[str, list[Answer]] = field(default_factory=dict)
    requests: list[ModelRequest] = field(default_factory=list)
    confidence: float = 0.8
    hold: asyncio.Event | None = None
    """When set, every call waits for it (to line calls up side by side)."""
    in_flight: int = 0
    most_in_flight: int = 0

    def said(self, start: str) -> list[ModelRequest]:
        return [one for one in self.requests if one.prompt.text.startswith(start)]

    async def complete(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0)
            if self.hold is not None:
                await self.hold.wait()
            answer = self._scripted(request.prompt.text)
            if answer is None:
                return self.usual(request)
            if isinstance(answer, BaseException):
                raise answer
            if isinstance(answer, ModelReply):
                return answer
            return answer(request)
        finally:
            self.in_flight -= 1

    def _scripted(self, text: str) -> Answer | None:
        matches = [key for key, answers in self.script.items() if text.startswith(key) and answers]
        if not matches:
            return None
        return self.script[max(matches, key=len)].pop(0)

    def usual(self, request: ModelRequest) -> ModelReply:
        words = request.prompt.text.split()
        kind, subject = words[0], words[1]
        if kind == "gather":
            return ModelReply(
                text=f"Made-up notes about {subject}. " * 30,
                usage=GATHER_USED,
                sources=links(subject),
            )
        if kind == "review":
            return ModelReply(json.dumps({"unsupported": [], "minor": []}), REVIEW_USED)
        spec = self.spec_of(words[2])
        if kind == "team":
            first_member = words[3].split(",")[0]
            return ModelReply(finding_reply(spec, links(first_member)[:1]), TEAM_USED)
        used = ESCALATE_USED if kind == "escalate" else JUDGE_USED
        return ModelReply(finding_reply(spec, links(subject)[:1], confidence=self.confidence), used)


def model_for(config: ResearchSettings, **options: Any) -> ScriptedModel:
    return ScriptedModel(spec_of=config.spec, **options)


__all__ = [
    "ESCALATE_USED",
    "GATHER_USED",
    "JUDGE_USED",
    "NOW",
    "PRICES",
    "REVIEW_USED",
    "SEASON",
    "TEAM_USED",
    "TODAY",
    "PlainPrompts",
    "ScriptedModel",
    "board_rows",
    "finding_reply",
    "keep_findings",
    "links",
    "made_up_finding",
    "model_for",
    "pack_for",
    "player",
    "settings",
]
