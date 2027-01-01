"""A stand-in ``claude`` program and a small evidence log, for the news agent runner."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from ontheclock.news.evidence import EvidenceStore

SCRIPT = """#!{python}
import json, os, re, sys, time
from pathlib import Path

home = Path({home!r})
scenario = json.loads((home / "scenario.json").read_text())
argv = sys.argv[1:]
if "auth" in argv:
    print(json.dumps(scenario.get("auth", {{"loggedIn": True, "authMethod": "claude.ai",
                                          "apiProvider": "firstParty"}})))
    sys.exit(0)
prompt = sys.stdin.read()
named = re.search(r'"team": "(\\w+)"', prompt)
of = {{"101": "KC", "102": "KC", "103": "DEN", "104": "NONE", "105": "LAR"}}
team = named.group(1) if named else of[re.search(r'"id": "(\\d+)"', prompt).group(1)]
log = home / "calls"
log.mkdir(exist_ok=True)
number = 0
while True:  # claimed by creating it: two calls at once must not take one number
    try:
        record = os.open(log / f"{{team}}-{{number}}.claim", os.O_CREAT | os.O_EXCL)
        break
    except FileExistsError:
        number += 1
os.close(record)
system = Path(argv[argv.index("--system-prompt-file") + 1]).read_text()
(log / f"{{team}}-{{number}}.json").write_text(json.dumps({{
    "argv": argv, "env": sorted(os.environ), "cwd": os.getcwd(), "files": os.listdir("."),
    "prompt": prompt, "system": system}}))
steps = scenario.get("teams", {{}}).get(team) or [scenario.get("default", {{}})]
step = steps[min(number, len(steps) - 1)]
time.sleep(step.get("sleep", 0))
if step.get("die"):
    sys.exit(7)
init = {{"type": "system", "subtype": "init", "tools": [], "mcp_servers": [],
        "apiKeySource": "none", "model": argv[argv.index("--model") + 1]}}
init.update(step.get("init", {{}}))
for name in step.get("unsaid", []):
    init.pop(name)
print("not json")
if not step.get("no_init"):
    print(json.dumps(init))
for info in step.get("limits", [step["limit"]] if "limit" in step else []):
    print(json.dumps({{"type": "rate_limit_event", "rate_limit_info": info}}))
result = {{"type": "result", "subtype": "success", "is_error": False,
          "result": step.get("say", "[]"),
          "usage": {{"input_tokens": 100, "cache_read_input_tokens": 20, "output_tokens": 7}}}}
result.update(step.get("result", {{}}))
print(json.dumps(result))
sys.exit(step.get("exit", 0))
"""

LOGGED = datetime(2026, 8, 15, 6, 0, tzinfo=UTC)
CUTOFF = datetime(2026, 8, 21, tzinfo=UTC)
WEEK_1 = date(2026, 9, 9)
DAY_URL = "https://storage.googleapis.com/data.gdeltproject.org/gdeltv3/gal/20260814"
ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/rosters/roster_2026.csv"
ROSTER = """season,team,position,gsis_id,full_name,sleeper_id
2026,KC,TE,00-1,Jordan Example,101
2026,KC,WR,00-2,Sam Sample,102
2026,DEN,RB,00-3,Casey Placeholder,103
2026,,QB,00-4,Drew Nobody,104
2026,LA,WR,00-5,Riley Ramsmith,105
2026,DEN,RB,00-6,Pat Unmapped,
"""
JORDAN = "Jordan Example hurts his hip"
CASEY = "Casey Placeholder is expected to miss six weeks"


def news(number: int, title: str, *players: str, **changes: Any) -> dict[str, Any]:
    item = {
        "item": number,
        "file": "20260814120000",
        "stored_at": "2026-08-14T12:00:00+00:00",
        "url": f"https://example.com/{number}",
        "domain": "example.com",
        "title": title,
        "desc": f"{title}, the team said.",
        "players": list(players),
        "published": "2026-08-14T11:00:00+00:00",
        "dated": True,
    }
    return item | changes


ITEMS = [news(1, JORDAN, "00-1"), news(2, CASEY, "00-3")]


def injury(
    player: str, name: str, quote: str, seq: int = 2, item: int = 1, **changes: Any
) -> dict[str, Any]:
    event = {
        "class": "injury",
        "player_id": player,
        "player_name": name,
        "detail": "out_short",
        "confidence": "medium",
        "evidence": [{"seq": seq, "item": item, "url": DAY_URL, "quote": quote}],
    }
    return event | changes


GOOD_KC = injury("101", "Jordan Example", JORDAN)
GOOD_DEN = injury("103", "Casey Placeholder", CASEY, item=2)


def build_store(out: Path, items: list[dict[str, Any]] | None = None) -> EvidenceStore:
    store = EvidenceStore(out)
    store.append("nflverse.rosters.2026", ROSTER_URL, ROSTER.encode(), LOGGED)
    body = "".join(json.dumps(i) + "\n" for i in (ITEMS if items is None else items))
    store.append("gdelt.gal", DAY_URL, body.encode(), LOGGED)
    return store


@dataclass
class Fake:
    home: Path
    program: str

    def set(self, **scenario: Any) -> None:
        (self.home / "scenario.json").write_text(json.dumps(scenario))

    def calls(self, team: str = "*") -> list[dict[str, Any]]:
        paths = sorted((self.home / "calls").glob(f"{team}-*.json"))
        return [json.loads(p.read_text()) for p in paths]


def make_fake(home: Path) -> Fake:
    home.mkdir()
    program = home / "claude"
    program.write_text(SCRIPT.format(python=sys.executable, home=str(home)))
    program.chmod(0o755)
    fake = Fake(home, str(program))
    fake.set()
    return fake


def say(*events: dict[str, Any]) -> dict[str, Any]:
    return {"say": json.dumps(list(events))}
