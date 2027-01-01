import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it } from "vitest";

import { CheatSheetApp } from "../src/cheatsheet/CheatSheetApp";
import { afterKeepers, keepersOf, keptLines, markKept, owedKeepers } from "../src/cheatsheet/kept";
import type { SheetFetch } from "../src/cheatsheet/load";
import type { Row } from "../src/cheatsheet/sheet";
import { saveMine } from "../src/site/keepers-mine";
import { loadLeagueForm } from "../src/site/league-form-later";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";

beforeAll(async () => void (await loadLeagueForm()));
afterEach(() => {
  cleanup();
  localStorage.clear();
});

const pick = (player: string, round: number) => ({
  player,
  name: `Player ${player}`,
  position: "RB",
  round,
});
const row = (id: string): Row => ({
  id,
  name: id,
  position: "RB",
  team: "KC",
  value: 1,
  points: 2,
  price: null,
  bidUpTo: null,
  adp: 1,
});
const league = (kept: string[], unset = false) => ({ kept, unset });

describe("who is kept", () => {
  it("is nobody in a league that starts fresh, whatever Keepers said", () => {
    expect(keepersOf(null, [pick("1", 3)])).toBeNull();
    expect(markKept([row("sleeper:1")], null)).toEqual([row("sleeper:1")]);
  });

  it("marks the league's players and your own, whatever way their ids are spelled", () => {
    const keepers = keepersOf(league(["2"]), [pick("1", 3)]);
    const marked = markKept([row("sleeper:1"), row("sleeper:2"), row("sleeper:3")], keepers);
    expect(marked.map((r) => r.kept)).toEqual(["yours", "league", undefined]);
  });

  it("takes the league's word once it lists one of the advised players", () => {
    const keepers = keepersOf(league(["1"]), [pick("1", 3), pick("2", 4)]);
    expect(keepers?.mine.map((p) => p.player)).toEqual(["1"]);
  });

  it("spends the later pick of your keeper's round, unless the board already has him", () => {
    const picks = [{ round: 1 }, { round: 2, n: 1 }, { round: 2, n: 2 }];
    const keepers = keepersOf(league([]), [pick("1", 2), pick("9", 12)]);
    const { left, spent } = afterKeepers(picks, keepers, new Set());
    expect(left).toEqual([{ round: 1 }, { round: 2, n: 1 }]);
    expect(spent.map((p) => p.player)).toEqual(["1"]);
    expect(afterKeepers(picks, keepers, new Set(["1"])).left).toHaveLength(3);
  });

  it("owes an auction keeper's price and spot until the draft holds him", () => {
    const keepers = keepersOf(league([]), [pick("1", 37)]);
    const rows = [row("sleeper:1")];
    expect(owedKeepers(keepers, rows, new Set())).toEqual([
      { id: "1", name: "Player 1", team: "KC", position: "RB", paid: 37 },
    ]);
    expect(owedKeepers(keepers, rows, new Set(["1"]))).toEqual([]);
  });

  it("says what it did", () => {
    const keepers = keepersOf({ ...league([], true), old: "An old read." }, [pick("1", 3)]);
    const rows = markKept([row("sleeper:1")], keepers);
    expect(keptLines(keepers!, rows, [pick("1", 3)])).toEqual([
      "1 kept player is marked: don't plan on them.",
      "Your keepers are the Keepers page's last answer.",
      "Round 3 goes to keeping Player 1.",
      "Your league hasn't set its keepers yet.",
      "An old read.",
    ]);
  });
});

const LEAGUE = "123456789012345678";
const player = (playerId: string, name: string, adp: number) => ({
  playerId,
  name,
  position: "RB",
  nflTeam: "KC",
  points: 300 - adp,
  value: 100 - adp,
  adp,
});

function served(leagueKind: string, auction: object | null = null): SheetFetch {
  const context = {
    season: "2027",
    settings: { teams: 4, rounds: 3, draftType: "snake", reversalRound: 0 },
    slotToManagerId: { "1": "m1", "2": "m2", "3": "m3", "4": "m4" },
    tradedPicks: [],
    managers: [],
    roster: { slots: { RB: 2 }, positionLimits: {} },
  };
  const sheet = {
    snapshot: { version: 1, picksMade: 0, context },
    advice: { advice: { auction, advice: { options: [] } }, projections: {} },
    availability: null,
    noOddsBecause: null,
    board: [
      player("sleeper:1", "Mine Back", 1),
      player("sleeper:2", "Their Back", 2),
      player("sleeper:3", "Open Back", 3),
    ],
  };
  return (url) => {
    const body = url.includes("/format")
      ? { leagueKind, kept: ["2"], keepersUnset: false }
      : url.includes("/sheet")
        ? sheet
        : {};
    return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  };
}

function open(leagueKind: string, auction: object | null = null) {
  saveSetup(localStorage, {
    ...DEFAULT_SETUP,
    source: { kind: "sleeper", id: LEAGUE },
    slot: 1,
    settingsRead: true,
    scoringChecked: true,
  });
  saveMine(`sleeper:${LEAGUE}`, [pick("1", 2)]);
  render(
    <CheatSheetApp
      serverUrl="https://otc.example"
      storage={localStorage}
      fetch={served(leagueKind, auction)}
    />,
  );
}

const picksTable = () => screen.getByRole("table").textContent ?? "";

describe("a keeper league's sheet", () => {
  it("marks kept players, leaves them out of the picks and uses up your round", async () => {
    open("keeper");
    await waitFor(() => expect(document.body.textContent).toContain("2 kept players are marked"));
    expect(document.body.textContent).toContain("Round 2 goes to keeping Player 1.");
    expect(document.body.textContent).toContain("Mine Back KC your keeper");
    expect(document.body.textContent).toContain("Their Back KC kept");
    expect(picksTable()).toContain("Open Back");
    expect(picksTable()).not.toContain("Their Back");
    expect(picksTable()).not.toContain("Mine Back");
    expect(picksTable()).not.toContain("2.04");
  });

  it("takes your keeper's price and spot out of an auction's money", async () => {
    open("keeper", { budgetLeft: 200, maxBid: 190, options: [] });
    const plan = await screen.findByRole("region", { name: /Your money/ });
    await waitFor(() => expect(plan.textContent).toContain("$2 yours: Player 1"));
    expect(plan.textContent).toContain("Your money: $200");
    expect(document.body.textContent).toContain("Your keepers cost $2 of your money.");
  });

  it("is untouched in a league that starts fresh", async () => {
    open("redraft");
    await screen.findByRole("article", { name: "Draft cheat sheet" });
    await new Promise((r) => setTimeout(r, 50));
    expect(document.body.textContent).not.toContain("kept");
    expect(picksTable()).toContain("2.04");
  });
});
